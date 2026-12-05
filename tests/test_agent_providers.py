"""Unit tests for agent providers, mock simulation, and ProviderFactory."""

import pytest

from app.agent.models import AgentRequest, ToolExecutionResult, ToolExecutionStatus
from app.agent.providers.factory import MockLLMProvider, ProviderFactory
from app.agent.providers.gemini import GeminiProvider


def test_provider_factory_resolution():
    """Verify ProviderFactory creates correct provider instances."""
    p_mock = ProviderFactory.create_provider(mode="mock")
    assert isinstance(p_mock, MockLLMProvider)

    p_det = ProviderFactory.create_provider(mode="deterministic")
    assert isinstance(p_det, MockLLMProvider)

    with pytest.raises(ValueError, match="Unknown agent provider mode"):
        ProviderFactory.create_provider(mode="invalid_mode")


def test_gemini_provider_missing_key_error():
    """Verify GeminiProvider raises clear error when API key is missing."""
    with pytest.raises(ValueError, match="Gemini API key is not configured"):
        GeminiProvider(api_key="")


def test_gemini_json_extractor():
    """Verify GeminiProvider._extract_json handles various LLM formatting styles."""
    # 1. Clean JSON
    raw = '{"intent": "drift", "planned_tools": []}'
    assert GeminiProvider._extract_json(raw)["intent"] == "drift"

    # 2. Markdown fenced JSON
    fenced = 'Here is the plan:\n```json\n{"intent": "recommend", "planned_tools": []}\n```'
    assert GeminiProvider._extract_json(fenced)["intent"] == "recommend"

    # 3. Text with embedded JSON brackets
    embedded = 'I have analyzed the request: {"intent": "summary", "planned_tools": []} end of message.'
    assert GeminiProvider._extract_json(embedded)["intent"] == "summary"

    # 4. Invalid text
    with pytest.raises(ValueError, match="Failed to extract valid JSON"):
        GeminiProvider._extract_json("No json here at all")


def test_mock_provider_simulated_errors():
    """Verify MockLLMProvider correctly simulates provider failure conditions."""
    req = AgentRequest(request_id="1", query="Summarize telemetry", user_id="synthetic_0001")

    # Quota
    p_quota = MockLLMProvider(simulate_error="quota")
    with pytest.raises(RuntimeError, match="quota exceeded"):
        p_quota.generate_plan(req, available_tools=[])

    # Timeout
    p_timeout = MockLLMProvider(simulate_error="timeout")
    with pytest.raises(TimeoutError, match="timed out"):
        p_timeout.generate_plan(req, available_tools=[])

    # Auth
    p_auth = MockLLMProvider(simulate_error="auth")
    with pytest.raises(RuntimeError, match="authentication failed"):
        p_auth.generate_plan(req, available_tools=[])


def test_mock_provider_synthesizes_from_tool_results():
    """Verify MockLLMProvider synthesis generates summary from tool results."""
    provider = MockLLMProvider()
    req = AgentRequest(request_id="1", query="Summarize telemetry", user_id="synthetic_0001")
    tool_res = [
        ToolExecutionResult(
            tool_name="get_behavioral_summary",
            status=ToolExecutionStatus.SUCCESS,
            data={"records_analyzed": 14},
            evidence_summary="Analyzed 14 days of telemetry for synthetic_0001.",
        )
    ]
    synthesis = provider.synthesize_findings(req, tool_res)
    assert "synthetic_0001" in synthesis["summary"]
    assert len(synthesis["findings"]) == 1
    assert "Analyzed 14 days" in synthesis["findings"][0]


def test_gemini_multipart_content_and_timeout_config(monkeypatch):
    """Verify GeminiProvider handles list content blocks and sets bounded timeout/retries."""
    from types import SimpleNamespace
    from unittest.mock import patch

    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "18.5")
    monkeypatch.setenv("LLM_MAX_RETRIES", "1")
    from app.core.config import get_settings
    get_settings.cache_clear()

    try:
        with patch("app.agent.providers.gemini.ChatGoogleGenerativeAI") as mock_chat_cls:
            prov = GeminiProvider(model_id="gemini-3.5-flash-lite", api_key="secret_test_key_xyz")
            call_kwargs = mock_chat_cls.call_args.kwargs
            assert call_kwargs["timeout"] == 18.5
            assert call_kwargs["max_retries"] == 1

            # Split token list blocks (mirrors LangChain Gemini 3.x responses)
            mock_chat_cls.return_value.invoke.return_value = SimpleNamespace(
                content=[
                    {"type": "text", "text": '```json\n{"intent": "drift_'},
                    {"type": "text", "text": 'analysis", "planned_tools": [{"tool_name": "detect_behavioral_drift", "arguments": {"user_id": "synthetic_0001"}}]}\n```'},
                ]
            )
            req = AgentRequest(request_id="req_mp", query="Check drift", user_id="synthetic_0001")
            plan = prov.generate_plan(req, available_tools=[{"name": "detect_behavioral_drift"}])
            assert plan.intent == "drift_analysis"
            assert len(plan.planned_tools) == 1
            assert plan.planned_tools[0].tool_name == "detect_behavioral_drift"

            # Verify error sanitization never echoes resolved API key
            mock_chat_cls.return_value.invoke.side_effect = RuntimeError("Upstream rejected key=secret_test_key_xyz")
            with pytest.raises(RuntimeError) as exc_info:
                prov.generate_plan(req, available_tools=[])
            assert "secret_test_key_xyz" not in str(exc_info.value)
    finally:
        get_settings.cache_clear()


def test_gemini_extract_json_rejects_non_object_or_invalid_planned_tools():
    """Verify non-dict JSON and invalid planned_tools entries fail validation."""
    from types import SimpleNamespace
    from unittest.mock import patch

    with pytest.raises(ValueError):
        GeminiProvider._extract_json('["not", "an", "object"]')

    with patch("app.agent.providers.gemini.ChatGoogleGenerativeAI") as mock_chat_cls:
        prov = GeminiProvider(model_id="gemini-3.5-flash-lite", api_key="test_key_abc")
        mock_chat_cls.return_value.invoke.return_value = SimpleNamespace(
            content=[{"type": "text", "text": '{"intent": "bad", "planned_tools": [{"arguments": {}}]}'}]
        )
        req = AgentRequest(request_id="req_bad", query="Summarize", user_id="synthetic_0001")
        with pytest.raises(RuntimeError, match="tool_name"):
            prov.generate_plan(req, available_tools=[])


def test_planning_fallback_disclosed_even_if_synthesis_succeeds():
    """Ensure LLM planning outage sets llm:deterministic_fallback even when synthesis succeeds."""
    from app.agent.agent import CognitiveTwinAgent
    from app.agent.providers import BaseLLMProvider

    class _PlannerFailSynthOkProvider(BaseLLMProvider):
        model_id = "gemini-3.5-flash-lite"

        def generate_plan(self, request, available_tools, iteration=0, prior_results=None):
            raise RuntimeError("503 UNAVAILABLE")

        def synthesize_findings(self, request, tool_results):
            return {
                "summary": f"Analyzed {len(tool_results)} tool output(s) for {request.user_id}.",
                "findings": [r.evidence_summary for r in tool_results],
                "fallback_used": False,
                "synthesis_provider": "gemini",
            }

    agent = CognitiveTwinAgent(provider=_PlannerFailSynthOkProvider(), mode="llm")
    resp = agent.run(
        AgentRequest(request_id="req_pf", query="Summarize behavioral telemetry", user_id="synthetic_0001"),
        allow_demo_mode=True,
    )
    assert resp.provider_mode == "llm:deterministic_fallback"
    assert any("planning unavailable" in lim.lower() for lim in resp.limitations_and_uncertainty)
    assert any(step.get("used_fallback") is True for step in resp.execution_trace if step.get("step") == "plan_step")
