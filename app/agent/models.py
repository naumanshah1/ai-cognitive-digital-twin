"""Agent data models and contracts for Milestone 8."""

from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Tuple
from pydantic import BaseModel, Field


class AgentMode(str, Enum):
    LLM = "llm"
    DETERMINISTIC = "deterministic"
    MOCK = "mock"


class ExecutionStatus(str, Enum):
    COMPLETED = "completed"
    PARTIAL = "partial"
    REJECTED = "rejected"
    FAILED = "failed"


class ToolExecutionStatus(str, Enum):
    SUCCESS = "success"
    INSUFFICIENT_DATA = "insufficient_data"
    REJECTED = "rejected"
    SKIPPED = "skipped"
    ERROR = "error"


class VerificationStatus(str, Enum):
    VERIFIED = "verified"
    PARTIALLY_VERIFIED = "partially_verified"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    UNVERIFIED = "unverified"
    REJECTED = "rejected"
    NON_ANALYTICAL = "non_analytical_clarification"


class DataProvenance(str, Enum):
    """Canonical input observation provenance categories."""

    REAL_USER_TELEMETRY = "real_user_telemetry"
    SYNTHETIC_DEMO_TELEMETRY = "synthetic_demo_telemetry"
    MIXED = "mixed"
    UNKNOWN = "unknown"


class TrainingDataProvenance(str, Enum):
    """Canonical training dataset provenance categories for ML models."""

    SYNTHETIC_COHORT = "synthetic_cohort"
    REAL_USER_COHORT = "real_user_cohort"
    MIXED = "mixed"
    NOT_APPLICABLE = "not_applicable"
    UNKNOWN = "unknown"


class PersonalizationScope(str, Enum):
    """Describes whether results use user observations, global model weights, or both."""

    USER_OBSERVATIONS_ONLY = "user_observations_only"
    GLOBAL_MODEL_PARAMETERS_ONLY = "global_model_parameters_only"
    USER_OBSERVATIONS_AND_GLOBAL_MODEL = "user_observations_and_global_model"
    INDIVIDUALLY_TRAINED_USER_MODEL = "individually_trained_user_model"
    UNKNOWN = "unknown"


_VALID_DATA_PROVENANCE = {e.value for e in DataProvenance}
_VALID_TRAINING_PROVENANCE = {e.value for e in TrainingDataProvenance}
_VALID_PERSONALIZATION_SCOPES = {e.value for e in PersonalizationScope}


def normalize_data_provenance(value: Optional[str]) -> str:
    """Return a canonical DataProvenance value, defaulting missing/ambiguous inputs to unknown."""
    if isinstance(value, str) and value in _VALID_DATA_PROVENANCE:
        return value
    return DataProvenance.UNKNOWN.value


def normalize_training_provenance(value: Optional[str]) -> str:
    """Return a canonical TrainingDataProvenance value, defaulting missing/ambiguous inputs to unknown."""
    if isinstance(value, str) and value in _VALID_TRAINING_PROVENANCE:
        return value
    return TrainingDataProvenance.UNKNOWN.value


def normalize_personalization_scope(value: Optional[str]) -> str:
    """Return a canonical PersonalizationScope value, defaulting missing/ambiguous inputs to unknown."""
    if isinstance(value, str) and value in _VALID_PERSONALIZATION_SCOPES:
        return value
    return PersonalizationScope.UNKNOWN.value


class AgentRequest(BaseModel):
    """Input contract for the Cognitive Digital Twin Agent."""
    request_id: str = Field(..., description="Unique request tracking identifier")
    query: str = Field(..., description="Natural language user request or goal")
    intent: Optional[str] = Field(None, description="Inferred or explicitly specified user intent")
    user_id: Optional[str] = Field(None, description="Authorized synthetic user identifier (e.g., 'synthetic_0001')")
    simulation_params: Optional[Dict[str, Any]] = Field(None, description="Optional what-if simulation parameters")
    constraints: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Execution constraints or parameters")


class ToolCallProposal(BaseModel):
    """Proposal from the planner to execute a registered tool."""
    tool_name: str = Field(..., description="Registered tool name")
    arguments: Dict[str, Any] = Field(default_factory=dict, description="Validated tool arguments")
    reason: str = Field(..., description="Rationale for selecting this tool")
    expected_output: str = Field(..., description="Expected utility from the tool output")


class ToolExecutionResult(BaseModel):
    """Result of an executed or rejected tool call."""
    tool_name: str = Field(..., description="Name of the tool executed")
    status: ToolExecutionStatus = Field(..., description="Execution outcome status")
    data: Optional[Dict[str, Any]] = Field(None, description="Structured output from the tool")
    evidence_summary: str = Field(..., description="Human and machine-readable evidence summary")
    error_message: Optional[str] = Field(None, description="Error details if execution failed")
    execution_time_ms: float = Field(0.0, description="Tool execution duration in milliseconds")
    data_source: str = Field(
        default=DataProvenance.UNKNOWN.value,
        description="Input observation provenance for this tool execution",
    )
    training_data_source: str = Field(
        default=TrainingDataProvenance.UNKNOWN.value,
        description="Training data provenance of any ML model used by this tool",
    )
    personalization_scope: str = Field(
        default=PersonalizationScope.UNKNOWN.value,
        description="Whether the tool uses user observations only or user inputs with a global model",
    )


class AgentPlan(BaseModel):
    """Proposed plan produced by LLM or deterministic planner."""
    intent: str = Field(..., description="Categorized query intent")
    rationale: str = Field(..., description="Planning reasoning")
    planned_tools: List[ToolCallProposal] = Field(default_factory=list, description="Ordered list of tool proposals")
    requires_clarification: bool = Field(False, description="True if query is ambiguous or unsupported")
    clarification_message: Optional[str] = Field(None, description="Message to user requesting clarification")


class VerificationFindings(BaseModel):
    """Findings from the application-side evidence verifier."""
    is_verified: bool = Field(..., description="Whether analytical response claims are fully grounded in successful tool results")
    verification_status: VerificationStatus = Field(
        default=VerificationStatus.UNVERIFIED,
        description="Explicit lifecycle verification classification",
    )
    analytical_verification: bool = Field(
        default=False,
        description="True only when analytical telemetry tools succeeded and all claims are grounded",
    )
    unsupported_claims: List[str] = Field(default_factory=list, description="Claims flagged as unsupported by evidence")
    disclosed_limitations: List[str] = Field(default_factory=list, description="Required limitations explicitly attached")
    missing_evidence: List[str] = Field(default_factory=list, description="Expected evidence that was not generated")
    sanitized_response: Optional[str] = Field(None, description="Sanitized summary text preserving supported claims")
    sanitized_findings: Optional[List[str]] = Field(None, description="Sanitized findings preserving supported items")


class AgentResponse(BaseModel):
    """Final output contract returned by the Cognitive Digital Twin Agent."""
    request_id: str = Field(..., description="Original request identifier")
    query: str = Field(..., description="Original user query")
    status: ExecutionStatus = Field(..., description="Overall execution status")
    summary: str = Field(..., description="Executive summary of the agent findings")
    findings: List[str] = Field(default_factory=list, description="Key evidence-grounded findings")
    recommendations: Optional[List[Dict[str, Any]]] = Field(None, description="Generated recommendations if requested")
    simulation_results: Optional[List[Dict[str, Any]]] = Field(None, description="What-if simulation results if requested")
    limitations_and_uncertainty: List[str] = Field(default_factory=list, description="Explicit uncertainty, OOD, or causal caveats")
    execution_trace: List[Dict[str, Any]] = Field(default_factory=list, description="Structured step-by-step execution trace")
    provider_mode: str = Field(..., description="Provider and mode indicator (e.g. 'llm:gemini' or 'deterministic')")
    verification: Optional[VerificationFindings] = Field(None, description="Verification report")
    data_source: str = Field(
        default=DataProvenance.UNKNOWN.value,
        description="Aggregated input observation provenance across contributing tools",
    )
    training_data_source: str = Field(
        default=TrainingDataProvenance.UNKNOWN.value,
        description="Aggregated model training data provenance across contributing tools",
    )
    personalization_scope: str = Field(
        default=PersonalizationScope.UNKNOWN.value,
        description="Whether outputs rely on user observations only or also global trained model parameters",
    )


def _aggregate_provenance_tuples(
    records: Sequence[Tuple[str, str, str]],
) -> Tuple[str, str, str]:
    """Aggregate (data_source, training_data_source, personalization_scope) across contributing calls."""
    if not records:
        return (
            DataProvenance.UNKNOWN.value,
            TrainingDataProvenance.UNKNOWN.value,
            PersonalizationScope.UNKNOWN.value,
        )

    obs_sources = {normalize_data_provenance(r[0]) for r in records}
    if DataProvenance.UNKNOWN.value in obs_sources:
        agg_data = DataProvenance.UNKNOWN.value
    elif DataProvenance.MIXED.value in obs_sources or (
        DataProvenance.REAL_USER_TELEMETRY.value in obs_sources
        and DataProvenance.SYNTHETIC_DEMO_TELEMETRY.value in obs_sources
    ):
        agg_data = DataProvenance.MIXED.value
    elif obs_sources == {DataProvenance.REAL_USER_TELEMETRY.value}:
        agg_data = DataProvenance.REAL_USER_TELEMETRY.value
    elif obs_sources == {DataProvenance.SYNTHETIC_DEMO_TELEMETRY.value}:
        agg_data = DataProvenance.SYNTHETIC_DEMO_TELEMETRY.value
    else:
        agg_data = DataProvenance.UNKNOWN.value

    train_sources = {normalize_training_provenance(r[1]) for r in records}
    ml_train_sources = train_sources - {TrainingDataProvenance.NOT_APPLICABLE.value}
    if not ml_train_sources:
        agg_train = TrainingDataProvenance.NOT_APPLICABLE.value
    elif TrainingDataProvenance.UNKNOWN.value in ml_train_sources:
        agg_train = TrainingDataProvenance.UNKNOWN.value
    elif len(ml_train_sources) == 1:
        agg_train = next(iter(ml_train_sources))
    else:
        agg_train = TrainingDataProvenance.MIXED.value

    scopes = {normalize_personalization_scope(r[2]) for r in records}
    if PersonalizationScope.UNKNOWN.value in scopes:
        agg_scope = PersonalizationScope.UNKNOWN.value
    elif PersonalizationScope.USER_OBSERVATIONS_AND_GLOBAL_MODEL.value in scopes or (
        PersonalizationScope.USER_OBSERVATIONS_ONLY.value in scopes
        and PersonalizationScope.GLOBAL_MODEL_PARAMETERS_ONLY.value in scopes
    ):
        agg_scope = PersonalizationScope.USER_OBSERVATIONS_AND_GLOBAL_MODEL.value
    elif len(scopes) == 1:
        agg_scope = next(iter(scopes))
    else:
        agg_scope = PersonalizationScope.UNKNOWN.value

    return agg_data, agg_train, agg_scope


def _extract_contributing_provenance(
    status_value: Any,
    data_source: Optional[str],
    training_data_source: Optional[str],
    personalization_scope: Optional[str],
) -> Optional[Tuple[str, str, str]]:
    """Extract canonical provenance tuple, gating model provenance/scope unless tool execution succeeded."""
    raw_status = getattr(status_value, "value", status_value)
    norm_status = str(raw_status).strip().lower()
    src = normalize_data_provenance(data_source)
    if norm_status == ToolExecutionStatus.SUCCESS.value:
        return (
            src,
            normalize_training_provenance(training_data_source),
            normalize_personalization_scope(personalization_scope),
        )
    if norm_status == ToolExecutionStatus.INSUFFICIENT_DATA.value and src != DataProvenance.UNKNOWN.value:
        # Insufficient-data checks inspected real/demo observations, but model inference did not run.
        return (
            src,
            TrainingDataProvenance.NOT_APPLICABLE.value,
            PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
        )
    return None


def aggregate_provenance_from_results(
    tool_results: Sequence[ToolExecutionResult],
) -> Tuple[str, str, str]:
    """Aggregate input provenance, model training provenance, and personalization scope from tool results."""
    contributing: List[Tuple[str, str, str]] = []
    for res in tool_results:
        item = _extract_contributing_provenance(
            res.status,
            res.data_source,
            res.training_data_source,
            res.personalization_scope,
        )
        if item is not None:
            contributing.append(item)
    return _aggregate_provenance_tuples(contributing)


def aggregate_provenance_from_tool_dicts(
    tools_called: Sequence[Dict[str, Any]],
) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Aggregate stored provenance from history `tools_called` entries without fabricating legacy values."""
    has_any_provenance = any(
        isinstance(t, dict) and "data_source" in t
        for t in (tools_called or [])
    )
    if not has_any_provenance:
        return None, None, None

    contributing: List[Tuple[str, str, str]] = []
    for entry in tools_called:
        if not isinstance(entry, dict):
            continue
        item = _extract_contributing_provenance(
            entry.get("status", ""),
            entry.get("data_source"),
            entry.get("training_data_source"),
            entry.get("personalization_scope"),
        )
        if item is not None:
            contributing.append(item)
    return _aggregate_provenance_tuples(contributing)


def describe_input_provenance(data_source: str) -> str:
    """Return human-readable description matching actual input observation provenance."""
    canonical = normalize_data_provenance(data_source)
    if canonical == DataProvenance.REAL_USER_TELEMETRY.value:
        return "recorded user behavioral telemetry"
    if canonical == DataProvenance.SYNTHETIC_DEMO_TELEMETRY.value:
        return "authorized synthetic demo telemetry"
    if canonical == DataProvenance.MIXED.value:
        return "mixed recorded user telemetry and synthetic demo telemetry"
    return "behavioral telemetry of unverified origin"


def build_provenance_disclosures(
    data_source: str,
    training_data_source: str,
    personalization_scope: str,
) -> List[str]:
    """Build explicit non-contradictory provenance disclosures separating input vs model training sources."""
    disclosures: List[str] = []
    norm_data = normalize_data_provenance(data_source)
    norm_train = normalize_training_provenance(training_data_source)
    norm_scope = normalize_personalization_scope(personalization_scope)

    if norm_data == DataProvenance.UNKNOWN.value:
        disclosures.append(
            "Input data provenance is unknown; observations cannot be confirmed as either real user or synthetic demo telemetry."
        )
    elif norm_data == DataProvenance.MIXED.value:
        disclosures.append(
            "Input observations combine multiple sources (recorded user telemetry and synthetic demo telemetry)."
        )

    if norm_train == TrainingDataProvenance.SYNTHETIC_COHORT.value:
        disclosures.append(
            "Predictive model parameters were trained globally on a synthetic behavioral cohort rather than individually trained on your personal telemetry."
        )
    elif norm_train == TrainingDataProvenance.UNKNOWN.value and norm_scope in (
        PersonalizationScope.USER_OBSERVATIONS_AND_GLOBAL_MODEL.value,
        PersonalizationScope.GLOBAL_MODEL_PARAMETERS_ONLY.value,
    ):
        disclosures.append(
            "Underlying model training data provenance could not be established ('unknown')."
        )
    elif norm_train == TrainingDataProvenance.MIXED.value:
        disclosures.append(
            "Predictive tools rely on models trained on mixed cohorts rather than single-user training data."
        )

    return disclosures


def build_deterministic_synthesis(
    request: AgentRequest,
    tool_results: Sequence[ToolExecutionResult],
    *,
    gemini_unavailable: bool = False,
) -> Dict[str, Any]:
    """Synthesize provenance-aware summary and findings strictly from executed tool results."""
    data_source, training_source, scope = aggregate_provenance_from_results(tool_results)
    findings = [r.evidence_summary for r in tool_results if r.evidence_summary]
    user_label = request.user_id or "unknown"

    if not tool_results:
        summary = (
            "Unable to synthesize analytical response without executed telemetry tools."
            if gemini_unavailable
            else "No tool operations were executed for this request."
        )
    else:
        source_phrase = describe_input_provenance(data_source)
        model_note = ""
        if normalize_training_provenance(training_source) == TrainingDataProvenance.SYNTHETIC_COHORT.value:
            model_note = (
                " Predictive estimates use global models trained on a synthetic behavioral cohort "
                "evaluated over these input observations."
            )
        elif normalize_training_provenance(training_source) == TrainingDataProvenance.UNKNOWN.value and (
            normalize_personalization_scope(scope)
            in (
                PersonalizationScope.USER_OBSERVATIONS_AND_GLOBAL_MODEL.value,
                PersonalizationScope.GLOBAL_MODEL_PARAMETERS_ONLY.value,
            )
        ):
            model_note = " Underlying model training data provenance is unknown."

        if gemini_unavailable:
            summary = (
                f"Deterministic evidence summary for user {user_label} generated from {len(tool_results)} "
                f"executed tool(s) over {source_phrase}.{model_note} (Gemini synthesis unavailable)"
            )
        else:
            summary = (
                f"Autonomous analysis completed for user {user_label} based on {len(tool_results)} "
                f"executed tool(s) using {source_phrase}.{model_note}"
            )

    return {
        "summary": summary,
        "findings": findings,
        "data_source": data_source,
        "training_data_source": training_source,
        "personalization_scope": scope,
    }
