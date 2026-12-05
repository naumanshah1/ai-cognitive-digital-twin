"""Pydantic schemas and strict input validators for persistent behavioural telemetry."""

from datetime import date, datetime, timezone
import math
from typing import Annotated, Any, Dict, List, Literal, Optional
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator


def _validate_strict_float(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Measurement must be a JSON number (booleans and strings are not permitted).")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError("Measurement must be a finite number (NaN and Infinity are not permitted).")
    return num


def _validate_strict_int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("Measurement must be a strict integer (booleans, floats, and strings are not permitted).")
    return value


def _validate_strict_optional_int(value: Any) -> Optional[int]:
    if value is None:
        return None
    return _validate_strict_int(value)


def _validate_utc_observed_at(value: Any) -> datetime:
    if isinstance(value, bool) or isinstance(value, (int, float)):
        raise ValueError("observed_at must be an ISO-8601 timestamp string with timezone information.")
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str):
        raw = value.strip()
        if not raw or ("T" not in raw and " " not in raw):
            raise ValueError("observed_at must be a full ISO-8601 timestamp including date, time, and timezone.")
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"Invalid ISO-8601 timestamp for observed_at: '{value}'.") from exc
    else:
        raise ValueError("observed_at must be an ISO-8601 timestamp string.")

    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("observed_at must include an explicit timezone offset (e.g. 'Z' or '+00:00').")

    return dt.astimezone(timezone.utc)


def _validate_optional_record_date(value: Any) -> Optional[date]:
    if value is None:
        return None
    if isinstance(value, datetime) or isinstance(value, bool) or isinstance(value, (int, float)):
        raise ValueError("record_date must be formatted as YYYY-MM-DD.")
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        raw = value.strip()
        try:
            return date.fromisoformat(raw)
        except ValueError as exc:
            raise ValueError(f"Invalid calendar date for record_date (expected YYYY-MM-DD): '{value}'.") from exc
    raise ValueError("record_date must be formatted as YYYY-MM-DD.")


StrictFloat = Annotated[float, BeforeValidator(_validate_strict_float)]
StrictInt = Annotated[int, BeforeValidator(_validate_strict_int)]
StrictOptionalInt = Annotated[Optional[int], BeforeValidator(_validate_strict_optional_int)]
StrictUtcDatetime = Annotated[datetime, BeforeValidator(_validate_utc_observed_at)]
StrictOptionalDate = Annotated[Optional[date], BeforeValidator(_validate_optional_record_date)]
TelemetrySourceFilter = Literal["all", "user_reported", "synthetic_demo"]
TelemetryRowSource = Literal["user_reported", "synthetic_demo"]


class TelemetryRecordInput(BaseModel):
    """Validated payload for ingesting one daily behavioural observation.

    Never accepts user_id from client payload; user ownership is strictly bound
    to the authenticated principal.
    """

    event_id: Optional[str] = Field(
        None,
        min_length=1,
        max_length=128,
        description="Optional stable client idempotency key for duplicate protection.",
    )
    observed_at: StrictUtcDatetime = Field(
        ...,
        description="ISO-8601 observation timestamp with timezone offset (normalized to UTC).",
    )
    record_date: StrictOptionalDate = Field(
        None,
        description="Optional YYYY-MM-DD observation date (defaults to UTC date of observed_at).",
    )

    sleep_hours: StrictFloat = Field(..., ge=0.0, le=24.0)
    sleep_quality: StrictOptionalInt = Field(None, ge=1, le=5)
    focus_duration_hours: StrictFloat = Field(..., ge=0.0, le=16.0)
    screen_time_hours: StrictFloat = Field(..., ge=0.0, le=24.0)
    tasks_planned: StrictInt = Field(..., ge=0, le=100)
    tasks_completed: StrictInt = Field(..., ge=0, le=100)
    task_difficulty_avg: StrictFloat = Field(..., ge=1.0, le=5.0)
    work_session_duration_hours: StrictFloat = Field(..., ge=0.0, le=16.0)
    inactivity_duration_hours: StrictFloat = Field(..., ge=0.0, le=16.0)
    interruption_count: StrictInt = Field(..., ge=0, le=200)
    mood_score: StrictOptionalInt = Field(None, ge=1, le=5)
    perceived_stress: StrictOptionalInt = Field(None, ge=1, le=5)
    productivity_score: StrictFloat = Field(..., ge=0.0, le=100.0)
    data_source: TelemetryRowSource = "user_reported"
    energy_level: StrictOptionalInt = Field(None, ge=1, le=10)
    stress_level_10: StrictOptionalInt = Field(None, ge=1, le=10)
    mood_label: Optional[str] = Field(None, max_length=32)
    breaks_count: StrictOptionalInt = Field(None, ge=0, le=30)
    distractions: Optional[str] = Field(None, max_length=500)
    notes: Optional[str] = Field(None, max_length=2000)

    @model_validator(mode="after")
    def validate_semantics_and_constraints(self) -> "TelemetryRecordInput":
        if self.event_id is not None:
            stripped = self.event_id.strip()
            if not stripped:
                raise ValueError("event_id cannot be blank whitespace when provided.")
            self.event_id = stripped

        utc_date = self.observed_at.date()
        if self.record_date is None:
            self.record_date = utc_date
        elif abs((utc_date - self.record_date).days) > 1:
            raise ValueError(
                f"record_date ({self.record_date.isoformat()}) does not align with observed_at UTC date ({utc_date.isoformat()})."
            )

        if self.tasks_completed > self.tasks_planned:
            raise ValueError(
                f"tasks_completed ({self.tasks_completed}) cannot exceed tasks_planned ({self.tasks_planned})."
            )
        if self.inactivity_duration_hours > self.work_session_duration_hours:
            raise ValueError(
                f"inactivity_duration_hours ({self.inactivity_duration_hours}) cannot exceed "
                f"work_session_duration_hours ({self.work_session_duration_hours})."
            )
        if self.focus_duration_hours > (self.work_session_duration_hours + 1e-4):
            raise ValueError(
                f"focus_duration_hours ({self.focus_duration_hours}) cannot exceed "
                f"work_session_duration_hours ({self.work_session_duration_hours})."
            )
        return self


class TelemetryBatchIngestRequest(BaseModel):
    """Bounded batch telemetry ingestion request."""

    records: List[TelemetryRecordInput] = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Batch of behavioural telemetry records (1 to 100 entries per request).",
    )


class TelemetryRecordResponse(BaseModel):
    """Public DTO representing a stored behavioural telemetry record."""

    id: str
    user_id: str
    event_id: str
    observed_at: datetime
    record_date: date
    sleep_hours: float
    sleep_quality: Optional[int] = None
    focus_duration_hours: float
    screen_time_hours: float
    tasks_planned: int
    tasks_completed: int
    task_difficulty_avg: float
    work_session_duration_hours: float
    inactivity_duration_hours: float
    interruption_count: int
    mood_score: Optional[int] = None
    perceived_stress: Optional[int] = None
    productivity_score: float
    data_source: str = "user_reported"
    energy_level: Optional[int] = None
    stress_level_10: Optional[int] = None
    mood_label: Optional[str] = None
    breaks_count: Optional[int] = None
    distractions: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime


class TelemetryIngestResponse(BaseModel):
    """Response returned after ingesting a single telemetry record."""

    status: Literal["created", "duplicate"]
    deduplicated: bool
    record: TelemetryRecordResponse


class TelemetryBatchIngestResponse(BaseModel):
    """Response returned after ingesting a telemetry batch."""

    ingested_count: int
    duplicate_count: int
    items: List[TelemetryIngestResponse]


class TelemetryListResponse(BaseModel):
    """Paginated chronological telemetry listing strictly scoped to the caller."""

    total: int
    limit: int
    offset: int
    items: List[TelemetryRecordResponse]


class TelemetryInsightsDateRange(BaseModel):
    """Inclusive UTC calendar date range covered by telemetry observations."""

    start: date
    end: date


class TelemetryInsightsPoint(BaseModel):
    """Single daily observation enriched with backend-engineered behavioural features."""

    record_date: date
    sleep_hours: float
    sleep_quality: Optional[int] = None
    focus_duration_hours: float
    screen_time_hours: float
    tasks_planned: int
    tasks_completed: int
    work_session_duration_hours: float
    inactivity_duration_hours: float
    interruption_count: int
    mood_score: Optional[int] = None
    perceived_stress: Optional[int] = None
    productivity_score: float
    task_completion_rate: Optional[float] = None
    work_session_utilization: Optional[float] = None
    inactivity_ratio: Optional[float] = None
    rolling_focus_std_7d: Optional[float] = None
    work_session_frequency_7d: Optional[float] = None


class TelemetryInsightsSummary(BaseModel):
    """Period-mean behavioural summary metrics derived from persisted telemetry."""

    focus_duration_hours: Optional[float] = None
    work_session_duration_hours: Optional[float] = None
    sleep_hours: Optional[float] = None
    screen_time_hours: Optional[float] = None
    interruption_count: Optional[float] = None
    inactivity_duration_hours: Optional[float] = None
    task_completion_rate: Optional[float] = None
    work_session_utilization: Optional[float] = None
    productivity_score: Optional[float] = None
    mood_score: Optional[float] = None
    perceived_stress: Optional[float] = None
    sleep_quality: Optional[float] = None


class TelemetryBaselineComparisonItem(BaseModel):
    """Comparison between the 30-day personal baseline window and the selected period."""

    metric: str
    unit: str
    baseline: Optional[float] = None
    recent: Optional[float] = None


class TelemetryFeatureMetricItem(BaseModel):
    """Feature-level descriptive summary with observed standard deviation and status."""

    key: str
    label: str
    baseline_mean: Optional[float] = None
    period_mean: Optional[float] = None
    observed_std: Optional[float] = None
    unit: str
    signal_status: str
    sample_count: int


class TelemetryInsightsResponse(BaseModel):
    """Authenticated user behavioural insights derived strictly from persisted telemetry."""

    user_id: str
    has_data: bool
    data_source: str
    user_reported_count: int = 0
    synthetic_demo_count: int = 0
    window_days_requested: int
    records_analyzed: int
    total_available_records: int
    date_range: Optional[TelemetryInsightsDateRange] = None
    available_date_range: Optional[TelemetryInsightsDateRange] = None
    data_completeness: float
    summary: Optional[TelemetryInsightsSummary] = None
    series: List[TelemetryInsightsPoint] = Field(default_factory=list)
    baseline_comparison: List[TelemetryBaselineComparisonItem] = Field(default_factory=list)
    feature_metrics: List[TelemetryFeatureMetricItem] = Field(default_factory=list)
    empirical_findings: List[str] = Field(default_factory=list)
    limitations: str


class TelemetryDriftDistributionStats(BaseModel):
    """Descriptive distribution summary for a single temporal window."""

    count: int
    mean: Optional[float] = None
    std: Optional[float] = None
    median: Optional[float] = None


class TelemetryDriftMethodology(BaseModel):
    """Exact statistical drift methodology metadata from app.ml.drift."""

    hypothesis_test: str
    multiple_testing_correction: str
    effect_size_metric: str
    divergence_metrics: List[str] = Field(default_factory=list)
    significance_alpha: float
    moderate_effect_threshold: float
    strong_effect_threshold: float
    psi_moderate_threshold: float
    psi_strong_threshold: float
    min_reference_samples: int
    min_comparison_samples: int


class TelemetryDriftFeatureItem(BaseModel):
    """Per-feature drift assessment serialized from FeatureDriftResult."""

    feature: str
    label: str
    unit: str
    status: str
    direction: str
    reference_summary: Optional[TelemetryDriftDistributionStats] = None
    comparison_summary: Optional[TelemetryDriftDistributionStats] = None
    mean_difference: Optional[float] = None
    median_difference: Optional[float] = None
    change_pct: Optional[float] = None
    cohens_d: Optional[float] = None
    wasserstein_distance: Optional[float] = None
    psi: Optional[float] = None
    p_value_raw: Optional[float] = None
    p_value_adjusted: Optional[float] = None
    is_statistically_significant: bool
    is_practically_meaningful: bool
    rationale: str


class TelemetryDriftTimelinePoint(BaseModel):
    """Empirical multi-day cohort summary derived from persisted user telemetry."""

    window_start: date
    window_end: date
    label: str
    sample_count: int
    avg_focus_hours: Optional[float] = None
    avg_productivity_score: Optional[float] = None
    productivity_std: Optional[float] = None
    mean_completion_rate: Optional[float] = None


class TelemetryDriftResponse(BaseModel):
    """Authenticated user behavioural drift assessment strictly from persisted telemetry."""

    user_id: str
    has_data: bool
    data_source: str
    user_reported_count: int = 0
    synthetic_demo_count: int = 0
    evaluation_date: Optional[date] = None
    available_date_range: Optional[TelemetryInsightsDateRange] = None
    total_available_records: int
    reference_window_days: int
    comparison_window_days: int
    reference_window: Optional[TelemetryInsightsDateRange] = None
    comparison_window: Optional[TelemetryInsightsDateRange] = None
    reference_sample_count: int
    comparison_sample_count: int
    overall_status: str
    evaluated_features_count: int
    drifted_features_count: int
    strong_drift_features: List[str] = Field(default_factory=list)
    tentative_drift_features: List[str] = Field(default_factory=list)
    insufficient_data_features: List[str] = Field(default_factory=list)
    methodology: TelemetryDriftMethodology
    feature_results: List[TelemetryDriftFeatureItem] = Field(default_factory=list)
    longitudinal_windows: List[TelemetryDriftTimelinePoint] = Field(default_factory=list)
    summary_narrative: str
    limitations: str


class TelemetryRecommendationItem(BaseModel):
    """Explainable behavioural recommendation derived strictly from user telemetry."""

    recommendation_id: str
    title: str
    category: str
    priority_label: Literal["HIGH", "MODERATE", "NORMAL"]
    priority_score: float
    confidence: str
    explanation: str
    observed_evidence: dict[str, Any] = Field(default_factory=dict)
    proposed_action: str
    rationale: str
    expected_direction: str
    limitations: str
    disclaimer: str
    user_status: Literal["active", "completed", "dismissed"] = "active"


class TelemetryRecommendationsResponse(BaseModel):
    """Authenticated user behavioural recommendations with full provenance and evidence."""

    user_id: str
    has_data: bool
    insufficient_data: bool
    data_source: str
    user_reported_count: int = 0
    synthetic_demo_count: int = 0
    training_data_source: str
    personalization_scope: str
    evaluation_date: Optional[date] = None
    available_date_range: Optional[TelemetryInsightsDateRange] = None
    monitoring_window: Optional[TelemetryInsightsDateRange] = None
    monitoring_window_days: int
    min_monitoring_days: int
    observations_in_window: int
    total_available_records: int
    completeness_ratio: float
    rules_evaluated: List[str] = Field(default_factory=list)
    rules_triggered: List[str] = Field(default_factory=list)
    recommendations: List[TelemetryRecommendationItem] = Field(default_factory=list)
    methodology: str
    disclaimer: str
    limitations: str


class TelemetrySimulationBaselineInputs(BaseModel):
    """Latest persisted observation parameters used as the simulation anchor."""

    record_date: date
    focus_duration_hours: float
    work_session_duration_hours: float
    sleep_hours: float
    screen_time_hours: float
    interruption_count: int
    tasks_planned: int
    tasks_completed: int
    inactivity_duration_hours: float
    observed_productivity_score: float
    work_session_utilization: Optional[float] = None
    task_completion_rate: Optional[float] = None
    inactivity_ratio: Optional[float] = None


class TelemetrySimulationBaselineResponse(BaseModel):
    """Authenticated user's persisted baseline and model readiness for what-if simulation."""

    user_id: str
    has_data: bool
    data_source: str
    user_reported_count: int = 0
    synthetic_demo_count: int = 0
    training_data_source: str
    personalization_scope: str
    origin_date: Optional[date] = None
    total_available_records: int
    baseline_inputs: Optional[TelemetrySimulationBaselineInputs] = None
    retrospective_baseline_prediction: Optional[float] = None
    forecasting_baseline_prediction: Optional[float] = None
    forecasting_eligible: bool = False
    forecasting_reason: Optional[str] = None
    parameter_mode_default: Literal["absolute", "relative"] = "absolute"
    feature_bounds: Dict[str, Dict[str, float]] = Field(default_factory=dict)
    limitations: str


class TelemetrySimulationChangeItem(BaseModel):
    """Observed delta between persisted baseline and hypothetical simulated parameter."""

    feature: str
    baseline_value: Optional[float] = None
    simulated_value: Optional[float] = None
    delta: Optional[float] = None
    recalculated: bool = False


class TelemetrySimulationRequest(BaseModel):
    """Validated hypothetical scenario request derived strictly for the authenticated user."""

    model_config = ConfigDict(extra="forbid")

    task_type: Literal["retrospective", "forecasting"] = "retrospective"
    parameter_mode: Literal["absolute", "relative"] = "absolute"
    modifications: Dict[str, Any] = Field(
        ...,
        min_length=1,
        description="Feature modifications keyed by allowed behavioral feature name.",
    )

    @model_validator(mode="after")
    def validate_modifications_numeric(self) -> "TelemetrySimulationRequest":
        if not self.modifications:
            raise ValueError("modifications cannot be empty.")
        for feat_name, raw_val in self.modifications.items():
            if isinstance(raw_val, bool) or not isinstance(raw_val, (int, float)):
                raise ValueError(
                    f"Modification '{feat_name}' must be a JSON number (booleans and strings are not permitted)."
                )
            num_val = float(raw_val)
            if not math.isfinite(num_val):
                raise ValueError(
                    f"Modification '{feat_name}' must be a finite number (NaN and Infinity are not permitted)."
                )
        return self


class TelemetrySimulationResponse(BaseModel):
    """Hypothetical simulation outcome executed cleanly without persisting telemetry mutations."""

    user_id: str
    has_data: bool
    insufficient_data: bool = False
    error_code: Optional[str] = None
    error: Optional[str] = None
    data_source: str
    user_reported_count: int = 0
    synthetic_demo_count: int = 0
    training_data_source: str
    personalization_scope: str
    task_type: str
    parameter_mode: Literal["absolute", "relative"]
    origin_date: Optional[date] = None
    baseline_prediction: Optional[float] = None
    simulated_prediction: Optional[float] = None
    prediction_delta: Optional[float] = None
    features_modified: List[str] = Field(default_factory=list)
    recalculated_features: List[str] = Field(default_factory=list)
    applied_changes: List[TelemetrySimulationChangeItem] = Field(default_factory=list)
    baseline_input: Dict[str, Any] = Field(default_factory=dict)
    simulated_input: Dict[str, Any] = Field(default_factory=dict)
    is_out_of_distribution: bool = False
    warnings: List[str] = Field(default_factory=list)
    persisted: bool = False
    non_causal_disclaimer: str
    limitations: str


class DailyCheckinInput(BaseModel):
    """Human-friendly end-of-day check-in questionnaire input."""

    model_config = ConfigDict(extra="forbid")

    record_date: StrictOptionalDate = None
    sleep_hours: StrictFloat = Field(..., ge=0.0, le=24.0)
    sleep_quality: Optional[StrictInt] = Field(None, ge=1, le=5)
    energy_level: Optional[StrictInt] = Field(None, ge=1, le=10)
    focus_hours: StrictFloat = Field(..., ge=0.0, le=16.0)
    screen_time_hours: StrictFloat = Field(..., ge=0.0, le=24.0)
    tasks_planned: StrictInt = Field(..., ge=1, le=100)
    tasks_completed: StrictInt = Field(..., ge=0, le=100)
    stress_level: Optional[StrictInt] = Field(None, ge=1, le=10)
    mood_label: Optional[str] = Field(None, max_length=32)
    breaks_count: Optional[StrictInt] = Field(None, ge=0, le=30)
    task_difficulty_avg: Optional[StrictFloat] = Field(3.0, ge=1.0, le=5.0)
    distractions: Optional[str] = Field(None, max_length=500)
    notes: Optional[str] = Field(None, max_length=2000)

    @model_validator(mode="after")
    def validate_checkin_semantics(self) -> "DailyCheckinInput":
        if self.tasks_completed > self.tasks_planned:
            raise ValueError("Completed tasks cannot exceed planned tasks.")
        if self.mood_label is not None:
            cleaned_mood = self.mood_label.strip()
            self.mood_label = cleaned_mood or None
        if self.distractions is not None:
            stripped_d = self.distractions.strip()
            self.distractions = stripped_d or None
        if self.notes is not None:
            stripped_n = self.notes.strip()
            self.notes = stripped_n or None
        return self


class DailyCheckinStatusResponse(BaseModel):
    """Status for a requested day check-in plus user data-provenance counts."""

    date: date
    checked_in: bool
    entry: Optional[TelemetryRecordResponse] = None
    user_reported_count: int = 0
    synthetic_demo_count: int = 0
    has_sample_data: bool = False


class PatternInsightItem(BaseModel):
    """Plain-language observational pattern summary derived from persisted daily logs."""

    pattern_id: str
    title: str
    category: str
    summary: str
    detail: str
    confidence_note: str
    sample_size: int
    metric_highlight: Optional[str] = None


class PersonalPatternsResponse(BaseModel):
    """Non-causal plain-language personal habit insights for the normal user view."""

    user_id: str
    has_data: bool
    has_sufficient_data: bool
    data_source: str
    user_reported_count: int = 0
    synthetic_demo_count: int = 0
    records_analyzed: int
    minimum_required: int = 5
    patterns: List[PatternInsightItem] = Field(default_factory=list)
    summary_message: str
    non_causal_note: str


class SampleDataDeleteResponse(BaseModel):
    """Result of removing synthetic demo records while preserving user-entered check-ins."""

    deleted_count: int
    remaining_user_reported_count: int
    message: str


class SuggestionFeedbackRequest(BaseModel):
    """Validated user feedback state update for a personalized suggestion."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["active", "completed", "dismissed"]


class SuggestionFeedbackResponse(BaseModel):
    """Persisted user suggestion feedback acknowledgement."""

    recommendation_id: str
    status: Literal["active", "completed", "dismissed"]
    message: str


class UserInsightPoint(BaseModel):
    """Daily series observation formatted for user Behavioural Insights visualizations."""

    record_date: date
    focus_hours: float
    sleep_hours: float
    screen_time_hours: float
    productivity_score: float
    completion_pct: float
    energy_level: float
    stress_level: float
    breaks_count: Optional[int] = None
    data_source: str = "user_reported"


class SleepGroupSummary(BaseModel):
    """Aggregate productivity & focus comparison across sleep-duration ranges."""

    label: str
    days_count: int
    avg_focus_hours: float
    avg_productivity_score: float
    avg_completion_pct: float


class BehaviouralNarrativeBlock(BaseModel):
    """Consistent user-friendly behavioural analysis block with observation, why, evidence & action."""

    title: str
    observation: str
    why_it_matters: str
    evidence_period: str
    action_suggestion: str
    what_if_params: Optional[Dict[str, float]] = None
    ask_prompt: Optional[str] = None
    metric_badge: Optional[str] = None


class BehaviouralShiftItem(BaseModel):
    """Plain-language summary of a meaningful recent shift translated from drift detection."""

    habit_area: str
    direction: Literal["higher", "lower", "shifted"]
    earlier_avg: Optional[float] = None
    recent_avg: Optional[float] = None
    unit: str
    summary: str
    why_it_matters: str
    action_suggestion: str


class ForecastPreview(BaseModel):
    """Plain-language LSTM next-day productivity trajectory estimate."""

    eligible: bool = False
    predicted_score: Optional[float] = None
    recent_avg_score: Optional[float] = None
    direction: Optional[Literal["higher", "lower", "steady"]] = None
    explanation: str
    disclaimer: str


class DistractionSummaryItem(BaseModel):
    """Observed distraction factor frequency across logged days."""

    label: str
    days_count: int


class UserBehaviouralAnalysisResponse(BaseModel):
    """Comprehensive human-friendly Behavioural Insights payload for normal users."""

    user_id: str
    has_data: bool
    has_sufficient_data: bool
    data_source: str
    user_reported_count: int = 0
    synthetic_demo_count: int = 0
    records_analyzed: int
    minimum_required: int = 5
    evidence_period_label: Optional[str] = None
    summary_headline: str
    non_clinical_note: str
    series: List[UserInsightPoint] = Field(default_factory=list)
    focus_analysis: Optional[BehaviouralNarrativeBlock] = None
    focus_high_days: int = 0
    focus_low_days: int = 0
    focus_consistency_label: Optional[str] = None
    sleep_and_productivity: Optional[BehaviouralNarrativeBlock] = None
    sleep_groups: List[SleepGroupSummary] = Field(default_factory=list)
    energy_and_stress: Optional[BehaviouralNarrativeBlock] = None
    avg_energy: Optional[float] = None
    avg_stress: Optional[float] = None
    screen_time_analysis: Optional[BehaviouralNarrativeBlock] = None
    top_distractions: List[DistractionSummaryItem] = Field(default_factory=list)
    behavioural_consistency: Optional[BehaviouralNarrativeBlock] = None
    personal_strengths: List[BehaviouralNarrativeBlock] = Field(default_factory=list)
    areas_to_improve: List[BehaviouralNarrativeBlock] = Field(default_factory=list)
    behavioural_changes: List[BehaviouralShiftItem] = Field(default_factory=list)
    changes_summary: Optional[str] = None
    forecast_preview: Optional[ForecastPreview] = None
