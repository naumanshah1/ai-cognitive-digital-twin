"""Evidence-grounded response verification and hallucination safeguard.

Heuristic Verification Scope & Limitations:
- Cross-checks numerical claims with `abs(val) > 10.0` or explicit decimals (including
  signed negative values and unit-suffixed numbers) against executed tool payloads while
  excluding hyphenated identifiers (e.g. `REC-DAT-001`) and calendar dates (`2026-05-10`).
- Performs lexical clinical and derogatory term checks via `validate_clinical_and_judgemental_safety`.
- Small ungrounded integers (`<= 10` without decimals), qualitative directional adjectives
  without numerical claims, and unnormalized ratio-vs-percentage phrasing (e.g. `0.75` vs
  `75%`) remain heuristic boundaries outside semantic/LLM-as-judge verification.
"""

import re
from typing import Any, Dict, List, Optional, Set, Tuple
from app.agent.models import (
    ToolExecutionResult,
    ToolExecutionStatus,
    VerificationFindings,
    VerificationStatus,
    aggregate_provenance_from_results,
    build_provenance_disclosures,
)
from app.agent.policies import validate_clinical_and_judgemental_safety

_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_.-])-?\d+(?:\.\d+)?")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def _collect_tool_numbers(tool_results: List[ToolExecutionResult]) -> Tuple[Set[str], Set[float]]:
    """Extract exact numeric strings and parsed floats present in executed tool payloads."""
    tool_data_str = " ".join(
        f"{t.data} {t.evidence_summary} {t.error_message}" for t in tool_results
    )
    tokens = set(_NUMBER_RE.findall(tool_data_str))
    floats: Set[float] = set()
    for tok in tokens:
        try:
            floats.add(round(float(tok), 4))
        except ValueError:
            continue
    return tokens, floats


def _find_provenance_contradictions(
    text: str,
    data_source: str,
    training_source: str,
) -> List[str]:
    """Flag text assertions that contradict verified input or model training provenance."""
    if not text:
        return []
    lowered = text.lower()
    issues: List[str] = []

    if training_source not in ("real_user_cohort", "individually_trained_user_model"):
        if (
            re.search(
                r"\b(individually\s+trained|retrained|trained)\s+(?:specifically\s+)?on\s+(?:your|the\s+user'?s)\s+(?:personal\s+|real\s+)?telemetry\b",
                lowered,
            )
            and "not individually trained" not in lowered
            and "rather than individually trained" not in lowered
        ):
            issues.append(
                "Claim that predictive models were trained on personal user telemetry contradicts verified model training provenance."
            )

    if data_source == "real_user_telemetry":
        if re.search(
            r"\b(?:all\s+)?(?:observations|telemetry|patterns|metrics|data)\s+(?:stem|are|come|came|derive|derived|originate|originated)\s+from\s+synthetic\b|\bsynthetic\s+(?:demo\s+)?telemetry\b",
            lowered,
        ) and not re.search(
            r"synthetic\s+(?:behavioral\s+)?cohort|trained\s+(?:globally\s+)?on\s+(?:a\s+)?synthetic",
            lowered,
        ):
            issues.append(
                "Input provenance contradiction: text describes synthetic telemetry for real_user_telemetry evidence."
            )
    elif data_source == "synthetic_demo_telemetry":
        if re.search(
            r"\b(?:real|recorded|persisted)\s+user\s+(?:behavioral\s+)?telemetry\b",
            lowered,
        ) and not re.search(r"\bnot\b[^.]{0,30}\b(?:real|recorded|persisted)\s+user", lowered):
            issues.append(
                "Input provenance contradiction: text describes real user telemetry for synthetic_demo_telemetry evidence."
            )
    elif data_source == "unknown":
        if re.search(
            r"\b(?:stem|come|came|derive|derived|originate|originated)\s+from\s+(?:real\s+user|recorded\s+user|synthetic(?:\s+demo)?)\s+(?:behavioral\s+)?telemetry\b",
            lowered,
        ) and not re.search(
            r"cannot\s+be\s+(?:confirmed|verified)|could\s+not\s+be\s+(?:confirmed|verified)|unknown",
            lowered,
        ):
            issues.append(
                "Input provenance contradiction: text claims a specific input telemetry origin when provenance is unknown."
            )

    return issues


def _find_text_issues(
    text: str,
    tool_tokens: Set[str],
    tool_floats: Set[float],
    has_tools: bool,
    data_source: str = "unknown",
    training_source: str = "unknown",
) -> List[str]:
    """Identify safety violations, provenance contradictions, and ungrounded numerical claims inside text."""
    issues: List[str] = []
    if not text:
        return issues

    is_safe, safety_violations = validate_clinical_and_judgemental_safety(text)
    if not is_safe:
        issues.extend(safety_violations)

    if not has_tools:
        return issues

    issues.extend(_find_provenance_contradictions(text, data_source, training_source))

    for num in _NUMBER_RE.findall(text):
        try:
            val = float(num)
        except ValueError:
            continue
        is_decimal = "." in num
        if (abs(val) > 10.0 or is_decimal) and num not in tool_tokens and round(val, 4) not in tool_floats:
            issues.append(f"Numerical claim '{num}' not found in any tool output data.")

    return issues


class EvidenceVerifier:
    """Verifies synthesized agent claims against executed tool outputs and safety policies."""

    def verify(
        self,
        summary: str,
        findings: List[str],
        tool_results: List[ToolExecutionResult],
        task_type: Optional[str] = None,
        response_kind: str = "analytical",
    ) -> VerificationFindings:
        """Run complete evidence verification pass on synthesized summary, findings, and tool outputs."""
        unsupported: List[str] = []
        limitations: List[str] = []
        missing_evidence: List[str] = []

        # Explicit non-analytical or early-rejected paths never fabricate analytical verification
        if response_kind == "rejected":
            safety_issues = _find_text_issues(summary, set(), set(), has_tools=False)
            limitations.append("Request was rejected prior to analytical execution.")
            sanitized_summary = summary
            if safety_issues:
                unsupported.extend(safety_issues)
                sanitized_summary = "Request rejected due to security or authorization policy."
            return VerificationFindings(
                is_verified=False,
                verification_status=VerificationStatus.REJECTED,
                analytical_verification=False,
                unsupported_claims=unsupported,
                disclosed_limitations=limitations,
                missing_evidence=["Analytical tools were not executed because the request was rejected."],
                sanitized_response=sanitized_summary,
                sanitized_findings=[],
            )

        if response_kind == "clarification":
            limitations.append(
                "Non-analytical clarification response: no behavioral telemetry tools were executed."
            )
            return VerificationFindings(
                is_verified=False,
                verification_status=VerificationStatus.NON_ANALYTICAL,
                analytical_verification=False,
                unsupported_claims=[],
                disclosed_limitations=limitations,
                missing_evidence=[],
                sanitized_response=summary,
                sanitized_findings=[],
            )

        # Partition executed tool results by outcome
        successful_tools: Dict[str, ToolExecutionResult] = {}
        insufficient_tools: List[ToolExecutionResult] = []
        rejected_tools: List[ToolExecutionResult] = []
        error_tools: List[ToolExecutionResult] = []

        for t in tool_results:
            if t.status == ToolExecutionStatus.REJECTED:
                rejected_tools.append(t)
                limitations.append(f"Tool '{t.tool_name}' was rejected by policy: {t.error_message}")
            elif t.status == ToolExecutionStatus.INSUFFICIENT_DATA or (
                isinstance(t.data, dict) and t.data.get("insufficient_data")
            ):
                insufficient_tools.append(t)
                msg = t.evidence_summary or str((t.data or {}).get("error", "Insufficient historical telemetry."))
                missing_evidence.append(msg)
                limitations.append(str((t.data or {}).get("error", "Insufficient historical telemetry.")))
            elif t.status == ToolExecutionStatus.ERROR or (
                isinstance(t.data, dict) and bool(t.data.get("error"))
            ):
                error_tools.append(t)
                err_txt = t.error_message or str((t.data or {}).get("error", "Execution error"))
                limitations.append(f"Tool '{t.tool_name}' failed during execution: {err_txt}")
            elif t.status == ToolExecutionStatus.SUCCESS and t.data is not None:
                successful_tools[t.tool_name] = t

        # What-if Simulation Specific Audits
        if "run_what_if_simulation" in successful_tools:
            sim_data = successful_tools["run_what_if_simulation"].data or {}
            if "error" not in sim_data:
                if sim_data.get("is_out_of_distribution", False):
                    limitations.append(
                        "Warning: Evaluated simulation scenario is outside the observed training data distribution."
                    )
                if not any(
                    "causal" in text.lower() or "hypothetical" in text.lower()
                    for text in [summary] + list(findings)
                ):
                    limitations.append(
                        "Counterfactual note: Simulated productivity differences are hypothetical model calculations, "
                        "not guaranteed real-world causal intervention outcomes."
                    )

        # Behavioral Drift Audits
        if "detect_behavioral_drift" in successful_tools:
            drift_data = successful_tools["detect_behavioral_drift"].data or {}
            if "error" not in drift_data:
                state = drift_data.get("overall_status") or drift_data.get("overall_state")
                limitations.append(
                    f"Statistical drift assessment: Current telemetry indicates state '{state}' with FDR control."
                )

        # Verify actual synthesized summary and findings against tool evidence
        tool_tokens, tool_floats = _collect_tool_numbers(tool_results)
        has_tools = len(tool_results) > 0
        agg_data_source, agg_training_source, agg_scope = aggregate_provenance_from_results(tool_results)

        for disclosure in build_provenance_disclosures(agg_data_source, agg_training_source, agg_scope):
            if disclosure not in limitations:
                limitations.append(disclosure)

        kept_sentences: List[str] = []
        summary_had_issues = False
        for sentence in [s for s in _SENTENCE_SPLIT_RE.split(summary.strip()) if s]:
            sent_issues = _find_text_issues(
                sentence,
                tool_tokens,
                tool_floats,
                has_tools=has_tools,
                data_source=agg_data_source,
                training_source=agg_training_source,
            )
            if sent_issues:
                summary_had_issues = True
                for issue in sent_issues:
                    if issue not in unsupported:
                        unsupported.append(issue)
            else:
                kept_sentences.append(sentence)

        sanitized_findings: List[str] = []
        for item in findings:
            item_issues = _find_text_issues(
                item,
                tool_tokens,
                tool_floats,
                has_tools=has_tools,
                data_source=agg_data_source,
                training_source=agg_training_source,
            )
            if item_issues:
                for issue in item_issues:
                    if issue not in unsupported:
                        unsupported.append(issue)
            else:
                sanitized_findings.append(item)

        if summary_had_issues:
            if kept_sentences:
                sanitized_summary = " ".join(kept_sentences)
            elif sanitized_findings:
                sanitized_summary = "Summary revised to exclude ungrounded claims; refer to verified findings below."
            else:
                sanitized_summary = (
                    "Generated summary contained ungrounded or policy-restricted claims that were removed."
                )
            sanitized_summary += (
                "\n\n[Verification Notice: Certain assertions could not be grounded in telemetry evidence and were removed.]"
            )
        else:
            sanitized_summary = summary

        # Classify explicit truthful verification status (never equate empty unsupported with verified)
        total_tools = len(tool_results)
        if total_tools == 0:
            missing_evidence.append("No analytical tools were executed for this request.")
            status = VerificationStatus.UNVERIFIED
            is_verified = False
        elif len(rejected_tools) == total_tools:
            status = VerificationStatus.REJECTED
            is_verified = False
        elif len(successful_tools) == 0:
            if len(insufficient_tools) > 0 and len(error_tools) == 0:
                status = VerificationStatus.INSUFFICIENT_EVIDENCE
            else:
                status = VerificationStatus.UNVERIFIED
            is_verified = False
        elif len(error_tools) > 0 or len(rejected_tools) > 0 or len(insufficient_tools) > 0:
            status = VerificationStatus.PARTIALLY_VERIFIED
            is_verified = False
        elif len(unsupported) > 0:
            status = (
                VerificationStatus.PARTIALLY_VERIFIED
                if sanitized_findings or kept_sentences
                else VerificationStatus.UNVERIFIED
            )
            is_verified = False
        else:
            status = VerificationStatus.VERIFIED
            is_verified = True

        return VerificationFindings(
            is_verified=is_verified,
            verification_status=status,
            analytical_verification=is_verified,
            unsupported_claims=unsupported,
            disclosed_limitations=limitations,
            missing_evidence=missing_evidence,
            sanitized_response=sanitized_summary,
            sanitized_findings=sanitized_findings,
        )
