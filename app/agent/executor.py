"""Tool execution engine with policy enforcement and telemetry tracing."""

import time
from typing import Any, Dict, Optional

from app.agent.models import (
    DataProvenance,
    PersonalizationScope,
    ToolCallProposal,
    ToolExecutionResult,
    ToolExecutionStatus,
    TrainingDataProvenance,
    normalize_data_provenance,
    normalize_personalization_scope,
    normalize_training_provenance,
)
from app.agent.policies import validate_tool_arguments
from app.agent.tools import TOOL_REGISTRY, tool_execution_scope
from app.ml.feature_aliases import DRIFT_STATUS_HUMAN_LABELS, humanize_feature_name


class ToolExecutor:
    """Executes registered tools with strict argument validation and telemetry."""

    def __init__(self, registry: Optional[Dict[str, Any]] = None):
        self.registry = registry or TOOL_REGISTRY

    def execute(
        self,
        proposal: ToolCallProposal,
        authorized_user: Optional[str] = None,
        db: Optional[Any] = None,
        allow_demo_mode: Optional[bool] = None,
    ) -> ToolExecutionResult:
        """Execute a tool call proposal with policy validation and identity binding."""
        start_time = time.perf_counter()
        tool_name = proposal.tool_name
        args = proposal.arguments.copy()

        # Always check policy against the explicit arguments first (catching spoofing attempts)
        is_valid, err_msg = validate_tool_arguments(tool_name, args, requested_user=authorized_user)
        if not is_valid:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            return ToolExecutionResult(
                tool_name=tool_name,
                status=ToolExecutionStatus.REJECTED,
                data=None,
                evidence_summary=f"Tool call rejected by policy: {err_msg}",
                error_message=err_msg,
                execution_time_ms=round(duration_ms, 2),
            )

        # Enforce authenticated user identity so tools cannot be overridden by arguments
        if authorized_user:
            args["user_id"] = authorized_user

        # 2. Tool Lookup
        func = self.registry.get(tool_name)
        if not func:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            return ToolExecutionResult(
                tool_name=tool_name,
                status=ToolExecutionStatus.ERROR,
                data=None,
                evidence_summary=f"Tool '{tool_name}' not found in registry.",
                error_message=f"Unregistered tool: {tool_name}",
                execution_time_ms=round(duration_ms, 2),
            )

        # 3. Safe Execution with propagated DB & demo-mode scope
        try:
            with tool_execution_scope(
                authorized_user=authorized_user,
                db=db,
                allow_demo_mode=allow_demo_mode,
            ):
                result_data = func(**args)
            duration_ms = (time.perf_counter() - start_time) * 1000.0

            # Build human-readable evidence summary while preserving original payload
            evidence = self._summarize_evidence(tool_name, result_data)
            tool_status, err_msg = self._classify_tool_outcome(result_data)
            data_source = (
                normalize_data_provenance(result_data.get("data_source"))
                if isinstance(result_data, dict)
                else DataProvenance.UNKNOWN.value
            )
            training_source = (
                normalize_training_provenance(result_data.get("training_data_source"))
                if isinstance(result_data, dict)
                else TrainingDataProvenance.UNKNOWN.value
            )
            personalization_scope = (
                normalize_personalization_scope(result_data.get("personalization_scope"))
                if isinstance(result_data, dict)
                else PersonalizationScope.UNKNOWN.value
            )

            return ToolExecutionResult(
                tool_name=tool_name,
                status=tool_status,
                data=result_data,
                evidence_summary=evidence,
                error_message=err_msg,
                execution_time_ms=round(duration_ms, 2),
                data_source=data_source,
                training_data_source=training_source,
                personalization_scope=personalization_scope,
            )
        except Exception as ex:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            return ToolExecutionResult(
                tool_name=tool_name,
                status=ToolExecutionStatus.ERROR,
                data=None,
                evidence_summary=f"Execution error in tool '{tool_name}': {str(ex)}",
                error_message=str(ex),
                execution_time_ms=round(duration_ms, 2),
            )

    @staticmethod
    def _classify_tool_outcome(data: Any) -> tuple[ToolExecutionStatus, Optional[str]]:
        """Distinguish a completed function call from analytical success, insufficient data, or error."""
        if not isinstance(data, dict):
            return ToolExecutionStatus.SUCCESS, None

        error_code = str(data.get("error_code") or "")
        error_msg = data.get("error")
        is_insufficient = bool(data.get("insufficient_data")) or error_code == "INSUFFICIENT_DATA"
        if is_insufficient:
            return (
                ToolExecutionStatus.INSUFFICIENT_DATA,
                str(error_msg or "Insufficient telemetry data for analytical execution."),
            )

        if error_code in ("USER_NOT_FOUND", "USER_INACTIVE", "DEMO_MODE_DISABLED", "UNAUTHORIZED_CROSS_USER"):
            return (
                ToolExecutionStatus.REJECTED,
                str(error_msg or error_code),
            )

        if error_msg or error_code:
            return (
                ToolExecutionStatus.ERROR,
                str(error_msg or error_code),
            )

        return ToolExecutionStatus.SUCCESS, None

    def _summarize_evidence(self, tool_name: str, data: Dict[str, Any]) -> str:
        """Produce structured textual evidence summary from tool output."""
        if not isinstance(data, dict):
            return str(data)

        if data.get("insufficient_data"):
            return f"Insufficient telemetry data for user {data.get('user_id')}: {data.get('error', 'Insufficient records.')}"

        if "error" in data:
            return f"Error: {data['error']}"

        if tool_name == "get_behavioral_summary":
            avgs = data.get("averages", {})
            return (
                f"Analyzed {data.get('records_analyzed', 0)} days for user {data.get('user_id')}. "
                f"Avg Focus: {avgs.get('focus_duration_hours')}h, "
                f"Avg Sleep: {avgs.get('sleep_hours')}h, "
                f"Avg Interruptions: {avgs.get('interruption_count')}, "
                f"Task Completion: {avgs.get('task_completion_rate')}, "
                f"Productivity Score: {avgs.get('actual_productivity_score')} pts."
            )

        if tool_name == "detect_behavioral_drift":
            state = str(data.get("overall_status") or data.get("overall_state", "unknown"))
            friendly_state = DRIFT_STATUS_HUMAN_LABELS.get(state, state.replace("_", " "))
            flagged = data.get("features_flagged_count", 0)
            flagged_names = [humanize_feature_name(str(f["feature"])) for f in data.get("flagged_features", [])]
            return (
                f"Drift assessment for user {data.get('user_id')}: {friendly_state} with "
                f"{flagged} shifted area(s): {', '.join(flagged_names) if flagged_names else 'none'}."
            )

        if tool_name == "generate_recommendations":
            count = data.get("total_recommendations", 0)
            recs = data.get("recommendations", [])
            categories = [str(r["category"]).replace("_", " ") for r in recs]
            return (
                f"Generated {count} prioritized recommendation(s) for user {data.get('user_id')} "
                f"in categories: {', '.join(set(categories)) if categories else 'none'}."
            )

        if tool_name == "run_what_if_simulation":
            delta = data.get("prediction_delta", 0.0)
            baseline = data.get("baseline_prediction", 0.0)
            sim = data.get("simulated_prediction", 0.0)
            task = data.get("task_type", "retrospective")
            ood = data.get("is_out_of_distribution", False)
            ood_str = " (Outside typical historical range)" if ood else ""
            raw_mods = data.get("features_modified") or data.get("modified_features") or []
            friendly_mods = [humanize_feature_name(str(m)) for m in raw_mods]
            return (
                f"What-if simulation ({task}): Baseline {baseline} -> Simulated {sim} "
                f"(Delta: {delta:+} pts){ood_str} for adjustments to {', '.join(friendly_mods) if friendly_mods else 'routine'}."
            )

        if tool_name == "predict_productivity":
            task = data.get("task_type", "retrospective")
            score = (
                data.get("predicted_productivity_score")
                if "predicted_productivity_score" in data
                else data.get("predicted_next_day_score")
            )
            return f"Productivity baseline prediction ({task}): {score} pts using model {data.get('model_type')}."

        return str(data)
