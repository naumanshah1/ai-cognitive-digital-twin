"""Google Gemini LLM provider implementation using langchain-google-genai."""

import json
import re
from typing import Any, Dict, List, Optional
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI

from app.agent.models import (
    AgentPlan,
    AgentRequest,
    DataProvenance,
    ToolCallProposal,
    ToolExecutionResult,
    TrainingDataProvenance,
    aggregate_provenance_from_results,
    build_deterministic_synthesis,
    describe_input_provenance,
)
from app.agent.providers import BaseLLMProvider
from app.core.config import get_settings


class GeminiProvider(BaseLLMProvider):
    """Integrates Google Gemini via LangChain for autonomous planning and synthesis."""

    def __init__(
        self,
        model_id: Optional[str] = None,
        api_key: Optional[str] = None,
        temperature: float = 0.1,
        timeout: Optional[float] = None,
        max_retries: Optional[int] = None,
    ):
        settings = get_settings()
        self.model_id = model_id or settings.llm_model
        if api_key is not None:
            resolved_key = api_key
        else:
            resolved_key = settings.effective_gemini_api_key

        if not resolved_key:
            raise ValueError(
                "Gemini API key is not configured. Set GEMINI_API_KEY in .env or provide it securely."
            )

        self._api_key = resolved_key
        self.timeout = float(timeout if timeout is not None else settings.llm_timeout_seconds)
        self.max_retries = int(max_retries if max_retries is not None else settings.llm_max_retries)

        self._llm = ChatGoogleGenerativeAI(
            model=self.model_id,
            google_api_key=resolved_key,
            temperature=temperature,
            timeout=self.timeout,
            max_retries=self.max_retries,
        )

    def _sanitize_error(self, ex: Exception) -> str:
        msg = str(ex)
        if getattr(self, "_api_key", None):
            msg = msg.replace(self._api_key, "[REDACTED]")
        return msg

    def generate_plan(
        self,
        request: AgentRequest,
        available_tools: List[Dict[str, Any]],
        iteration: int = 0,
        prior_results: Optional[List[ToolExecutionResult]] = None,
    ) -> AgentPlan:
        """Prompt Gemini to analyze the request and propose approved tool calls."""
        tools_str = json.dumps(available_tools, indent=2)

        prior_results_str = ""
        if prior_results:
            prior_results_str = "\nPrior Tool Execution Results:\n" + "\n".join(
                f"- {r.tool_name} ({r.status.value}): {r.evidence_summary}"
                for r in prior_results
            )

        system_prompt = (
            "You are the Cognitive Digital Twin Autonomous Planning Engine.\n"
            "Analyze the user's natural language request and select ONLY appropriate tools from the allowlist.\n"
            "Rules:\n"
            "1. You must output VALID JSON only with this schema:\n"
            "   {\n"
            "     \"intent\": \"<intent_category>\",\n"
            "     \"rationale\": \"<why these tools were chosen>\",\n"
            "     \"planned_tools\": [\n"
            "       {\"tool_name\": \"<name>\", \"arguments\": {<args>}, \"reason\": \"<why>\", \"expected_output\": \"<output>\"}\n"
            "     ],\n"
            "     \"requires_clarification\": false,\n"
            "     \"clarification_message\": null\n"
            "   }\n"
            "2. Never diagnose clinical illness (no burnout, depression, or psychiatric claims).\n"
            "3. If prior tools already answered the request, return empty planned_tools.\n"
            "4. Do NOT hallucinate tool names. Choose ONLY from the registered tools.\n"
            f"Available Tools:\n{tools_str}"
        )

        user_content = (
            f"User Query: {request.query}\n"
            f"Target User ID: {request.user_id or 'unspecified'}\n"
            f"Explicit Parameters: {request.simulation_params or {}}\n"
            f"{prior_results_str}"
        )

        try:
            response = self._llm.invoke([
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_content),
            ])
            parsed = self._extract_json(response.content)
            raw_planned = parsed.get("planned_tools", [])
            if not isinstance(raw_planned, list):
                raise ValueError("Gemini plan 'planned_tools' must be a JSON array.")

            planned: List[ToolCallProposal] = []
            for t in raw_planned:
                if not isinstance(t, dict) or not isinstance(t.get("tool_name"), str) or not t["tool_name"].strip():
                    raise ValueError("Gemini plan entry must be an object with a non-empty 'tool_name'.")
                args = t.get("arguments", {})
                if args is None:
                    args = {}
                if not isinstance(args, dict):
                    raise ValueError(f"Arguments for planned tool '{t['tool_name']}' must be a JSON object.")
                planned.append(
                    ToolCallProposal(
                        tool_name=t["tool_name"],
                        arguments=args,
                        reason=str(t.get("reason") or "Selected by Gemini planner"),
                        expected_output=str(t.get("expected_output") or "Structured telemetry evidence"),
                    )
                )

            return AgentPlan(
                intent=str(parsed.get("intent") or "general_query"),
                rationale=str(parsed.get("rationale") or "Plan generated by Gemini LLM"),
                planned_tools=planned,
                requires_clarification=bool(parsed.get("requires_clarification", False)),
                clarification_message=(
                    str(parsed["clarification_message"])
                    if parsed.get("clarification_message") is not None
                    else None
                ),
            )
        except Exception as ex:
            err_msg = self._sanitize_error(ex)
            err_lower = err_msg.lower()
            if "not found" in err_lower or "404" in err_lower:
                raise RuntimeError(
                    f"Gemini model '{self.model_id}' was not found or is unavailable on this account. "
                    "Use a currently supported model such as 'gemini-3.5-flash-lite'. "
                    f"Underlying error: {err_msg}"
                ) from ex
            if "503" in err_lower or "unavailable" in err_lower or "high demand" in err_lower:
                raise RuntimeError(
                    f"Gemini service temporarily unavailable (503) for model '{self.model_id}'."
                ) from ex
            if "timeout" in err_lower or "timed out" in err_lower or "deadline" in err_lower:
                raise TimeoutError(
                    f"Gemini API request timed out after {self.timeout}s for model '{self.model_id}'."
                ) from ex
            if "quota" in err_lower or "429" in err_lower or "rate limit" in err_lower:
                raise RuntimeError(
                    f"Gemini API quota exceeded or rate limit reached for model '{self.model_id}'."
                ) from ex
            if "api_key" in err_lower or "authentication" in err_lower or "403" in err_lower or "401" in err_lower:
                raise RuntimeError("Gemini API authentication failed. Verify API key validity.") from ex
            raise RuntimeError(f"Gemini planning failed: {err_msg}") from ex

    def synthesize_findings(
        self,
        request: AgentRequest,
        tool_results: List[ToolExecutionResult],
    ) -> Dict[str, Any]:
        """Prompt Gemini to synthesize verified findings and an executive summary from evidence."""
        data_source, training_source, scope = aggregate_provenance_from_results(tool_results)
        evidence_lines = [
            (
                f"Tool: {r.tool_name} | Status: {r.status.value} | "
                f"Input Data Source: {r.data_source} | Training Data Source: {r.training_data_source} | "
                f"Personalization Scope: {r.personalization_scope}\n"
                f"Evidence: {r.evidence_summary}\n"
            )
            for r in tool_results
        ]
        evidence_text = "\n".join(evidence_lines)

        if data_source == DataProvenance.UNKNOWN.value:
            provenance_rule = (
                "3. Input data provenance is UNKNOWN. Explicitly avoid claiming whether observations are real user telemetry or synthetic telemetry."
            )
        else:
            provenance_rule = (
                f"3. Accurately state that input observations come from {describe_input_provenance(data_source)}. "
                "Do NOT claim real user telemetry is synthetic, and do NOT claim synthetic demo telemetry is real user data."
            )

        if training_source == TrainingDataProvenance.SYNTHETIC_COHORT.value:
            model_rule = (
                "6. Any predictive ML model parameters were trained globally on a synthetic cohort, NOT individually trained on the user's personal telemetry."
            )
        elif training_source == TrainingDataProvenance.UNKNOWN.value:
            model_rule = (
                "6. Do NOT invent or claim model training data provenance where it is unknown or not applicable."
            )
        else:
            model_rule = (
                "6. Distinguish input observations from model training data and never claim a model was individually trained on user telemetry."
            )

        system_prompt = (
            "You are the Cognitive Digital Twin Behavioral Intelligence Synthesizer.\n"
            "Synthesize an evidence-grounded response strictly adhering to the executed tool outputs.\n"
            "Rules:\n"
            "1. Output valid JSON only with keys 'summary' (str) and 'findings' (list of str).\n"
            "2. Ground every single claim in the provided tool outputs. Do not invent metrics.\n"
            f"{provenance_rule}\n"
            "4. NEVER assert clinical diagnoses (no burnout, depression, or anxiety).\n"
            "5. NEVER claim that simulated score changes are proven causal guarantees.\n"
            "7. Write warm, clear, everyday language in 'summary' and 'findings'. NEVER output raw snake_case variable keys "
            "(write 'sleep duration', 'deep focus time', 'screen time', 'stress level') or raw enum codes (write 'noticeable change in your recent routine' instead of 'strong_drift').\n"
            f"{model_rule}"
        )

        user_content = (
            f"User Query: {request.query}\n"
            f"Target User: {request.user_id}\n"
            f"Aggregated Input Data Provenance: {data_source}\n"
            f"Model Training Data Provenance: {training_source}\n"
            f"Personalization Scope: {scope}\n\n"
            f"Executed Tool Evidence:\n{evidence_text}"
        )

        try:
            response = self._llm.invoke([
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_content),
            ])
            parsed = self._extract_json(response.content)
            raw_summary = parsed.get("summary")
            summary_str = str(raw_summary).strip() if isinstance(raw_summary, str) else ""
            raw_findings = parsed.get("findings")
            if isinstance(raw_findings, list):
                findings_list = [str(item) for item in raw_findings if str(item).strip()]
            else:
                findings_list = [r.evidence_summary for r in tool_results]
            return {
                "summary": summary_str or "Analysis completed based on recorded evidence.",
                "findings": findings_list,
                "fallback_used": False,
                "synthesis_provider": "gemini",
                "data_source": data_source,
                "training_data_source": training_source,
                "personalization_scope": scope,
            }
        except Exception as ex:
            # Deterministic fallback synthesis on LLM error (never leak secrets or raw exception text)
            err_type = type(ex).__name__
            fallback = build_deterministic_synthesis(request, tool_results, gemini_unavailable=True)
            fallback.update({
                "fallback_used": True,
                "fallback_reason": (
                    f"Gemini synthesis unavailable ({err_type}); deterministic evidence summary applied."
                ),
                "synthesis_provider": "deterministic_fallback",
            })
            return fallback

    @staticmethod
    def _extract_response_text(content: Any) -> str:
        """Normalize string or LangChain multi-part content blocks into plain text."""
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts: List[str] = []
            for block in content:
                if isinstance(block, str):
                    parts.append(block)
                elif isinstance(block, dict):
                    block_type = block.get("type")
                    text_val = block.get("text")
                    if isinstance(text_val, str) and (block_type is None or block_type == "text"):
                        parts.append(text_val)
                elif hasattr(block, "text") and isinstance(getattr(block, "text"), str):
                    parts.append(getattr(block, "text"))
            return "".join(parts)
        if hasattr(content, "text") and isinstance(getattr(content, "text"), str):
            return getattr(content, "text")
        return str(content)

    @classmethod
    def _extract_json(cls, content: Any) -> Dict[str, Any]:
        """Safely extract JSON object from plain text, markdown fences, or LangChain blocks."""
        text_clean = cls._extract_response_text(content).strip()

        def _parse_dict(candidate: str) -> Optional[Dict[str, Any]]:
            parsed = json.loads(candidate)
            if not isinstance(parsed, dict):
                raise ValueError("LLM JSON response must be a JSON object.")
            return parsed

        # Try direct parse
        try:
            parsed = _parse_dict(text_clean)
            if parsed is not None:
                return parsed
        except json.JSONDecodeError:
            pass

        # Match ```json ... ``` blocks
        match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text_clean, re.DOTALL)
        if match:
            try:
                parsed = _parse_dict(match.group(1))
                if parsed is not None:
                    return parsed
            except json.JSONDecodeError:
                pass

        # Fallback: search for first { to last }
        start = text_clean.find("{")
        end = text_clean.rfind("}")
        if start != -1 and end != -1 and end > start:
            try:
                parsed = _parse_dict(text_clean[start : end + 1])
                if parsed is not None:
                    return parsed
            except json.JSONDecodeError:
                pass

        raise ValueError(f"Failed to extract valid JSON from LLM response: {text_clean[:200]}...")
