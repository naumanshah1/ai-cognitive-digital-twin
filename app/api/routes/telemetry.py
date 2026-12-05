"""Authenticated behavioural telemetry ingestion and retrieval API endpoints."""

from datetime import date
from typing import Literal, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import (
    AuthenticatedPrincipal,
    check_rate_limit,
    check_telemetry_ingest_rate_limit,
    get_current_user,
)
from app.api.schemas.telemetry import (
    DailyCheckinInput,
    DailyCheckinStatusResponse,
    PersonalPatternsResponse,
    SampleDataDeleteResponse,
    SuggestionFeedbackRequest,
    SuggestionFeedbackResponse,
    TelemetryBatchIngestRequest,
    TelemetryBatchIngestResponse,
    TelemetryDriftResponse,
    TelemetryIngestResponse,
    TelemetryInsightsResponse,
    TelemetryListResponse,
    TelemetryRecommendationsResponse,
    TelemetryRecordInput,
    TelemetryRecordResponse,
    TelemetrySimulationBaselineResponse,
    TelemetrySimulationRequest,
    TelemetrySimulationResponse,
    TelemetrySourceFilter,
    UserBehaviouralAnalysisResponse,
)
from app.core.config import get_settings
from app.db.session import get_db
from app.services.telemetry_service import (
    TelemetryAccountError,
    TelemetryConflictError,
    TelemetryService,
)

router = APIRouter(prefix="/api/v1/telemetry", tags=["Telemetry"])


async def enforce_telemetry_payload_size(request: Request) -> None:
    """Enforce request body size bounds prior to parsing telemetry payloads."""
    settings = get_settings()
    max_bytes = settings.telemetry_max_payload_bytes
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > max_bytes:
                raise HTTPException(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    detail=f"Telemetry payload exceeds maximum allowed size of {max_bytes} bytes.",
                )
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid Content-Length header.",
            )

    raw_body = await request.body()
    if len(raw_body) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Telemetry payload exceeds maximum allowed size of {max_bytes} bytes.",
        )


def _require_registered_active_user(db: Session, principal: AuthenticatedPrincipal) -> None:
    try:
        TelemetryService.verify_active_registered_user(db, principal.user_id)
    except TelemetryAccountError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc


@router.post(
    "",
    response_model=TelemetryIngestResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(check_telemetry_ingest_rate_limit), Depends(enforce_telemetry_payload_size)],
    summary="Ingest single daily behavioural telemetry record",
    description="Stores a validated behavioural observation strictly under the authenticated user identity with idempotency protection.",
)
def ingest_telemetry_record(
    payload: TelemetryRecordInput,
    response: Response,
    current_user: AuthenticatedPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TelemetryIngestResponse:
    """Ingest one behavioural telemetry observation scoped exclusively to current_user."""
    _require_registered_active_user(db, current_user)
    try:
        row, created = TelemetryService.ingest_record(
            db=db,
            user_id=current_user.user_id,
            payload=payload,
        )
    except TelemetryConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except TelemetryAccountError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    if not created:
        response.status_code = status.HTTP_200_OK

    return TelemetryIngestResponse(
        status="created" if created else "duplicate",
        deduplicated=not created,
        record=TelemetryService.to_response(row),
    )


@router.post(
    "/batch",
    response_model=TelemetryBatchIngestResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(check_telemetry_ingest_rate_limit), Depends(enforce_telemetry_payload_size)],
    summary="Ingest batch of daily behavioural telemetry records",
    description="Validates and stores up to 100 behavioural observations idempotently under the authenticated user.",
)
def ingest_telemetry_batch(
    payload: TelemetryBatchIngestRequest,
    response: Response,
    current_user: AuthenticatedPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings=Depends(get_settings),
) -> TelemetryBatchIngestResponse:
    """Ingest a bounded batch of telemetry observations scoped exclusively to current_user."""
    _require_registered_active_user(db, current_user)
    if len(payload.records) > settings.telemetry_max_batch_size:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Batch size {len(payload.records)} exceeds maximum allowed limit ({settings.telemetry_max_batch_size}).",
        )

    try:
        items, ingested_count, duplicate_count = TelemetryService.ingest_batch(
            db=db,
            user_id=current_user.user_id,
            payloads=payload.records,
        )
    except TelemetryConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except TelemetryAccountError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    if ingested_count == 0:
        response.status_code = status.HTTP_200_OK

    return TelemetryBatchIngestResponse(
        ingested_count=ingested_count,
        duplicate_count=duplicate_count,
        items=items,
    )


@router.get(
    "",
    response_model=TelemetryListResponse,
    summary="List authenticated user behavioural telemetry",
    description="Returns paginated, chronologically ordered behavioural telemetry strictly for the authenticated caller.",
)
def list_my_telemetry(
    start_date: Optional[date] = Query(None, description="Inclusive start record_date (YYYY-MM-DD)"),
    end_date: Optional[date] = Query(None, description="Inclusive end record_date (YYYY-MM-DD)"),
    limit: int = Query(30, ge=1, le=200, description="Maximum records to return"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    order: Literal["asc", "desc"] = Query("asc", description="Chronological sort order"),
    source_filter: TelemetrySourceFilter = Query("all", description="Filter by record provenance"),
    current_user: AuthenticatedPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TelemetryListResponse:
    """Retrieve persisted telemetry scoped exclusively to the authenticated caller."""
    _require_registered_active_user(db, current_user)
    if start_date is not None and end_date is not None and start_date > end_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="start_date cannot be later than end_date.",
        )

    records, total = TelemetryService.list_user_telemetry(
        db=db,
        user_id=current_user.user_id,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
        offset=offset,
        order=order,
        source_filter=source_filter,
    )

    return TelemetryListResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[TelemetryService.to_response(r) for r in records],
    )


@router.get(
    "/insights",
    response_model=TelemetryInsightsResponse,
    summary="Get period-scoped behavioural insights for authenticated user",
    description="Derives longitudinal metrics and engineered features strictly from the authenticated user's persisted telemetry.",
)
def get_my_telemetry_insights(
    days: int = Query(14, ge=1, le=365, description="Lookback period length in days"),
    start_date: Optional[date] = Query(None, description="Optional inclusive start record_date (YYYY-MM-DD)"),
    end_date: Optional[date] = Query(None, description="Optional inclusive end record_date (YYYY-MM-DD)"),
    source_filter: TelemetrySourceFilter = Query("all", description="Filter by record provenance"),
    current_user: AuthenticatedPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TelemetryInsightsResponse:
    """Compute behavioural insights strictly for current_user without synthetic fallback."""
    _require_registered_active_user(db, current_user)
    if start_date is not None and end_date is not None and start_date > end_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="start_date cannot be later than end_date.",
        )
    return TelemetryService.get_behavioral_insights(
        db=db,
        user_id=current_user.user_id,
        days=days,
        start_date=start_date,
        end_date=end_date,
        source_filter=source_filter,
    )


@router.get(
    "/drift",
    response_model=TelemetryDriftResponse,
    summary="Get longitudinal behavioural drift assessment for authenticated user",
    description=(
        "Evaluates distribution shifts strictly from the authenticated user's persisted telemetry using "
        "Mann-Whitney U, Benjamini-Hochberg FDR, Cohen's d, PSI, and Wasserstein-1 distance."
    ),
)
def get_my_telemetry_drift(
    reference_days: int = Query(14, ge=7, le=180, description="Historical reference baseline window in days"),
    comparison_days: int = Query(7, ge=4, le=90, description="Recent comparison monitoring window in days"),
    source_filter: TelemetrySourceFilter = Query("all", description="Filter by record provenance"),
    current_user: AuthenticatedPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TelemetryDriftResponse:
    """Compute longitudinal behavioural drift strictly for current_user without synthetic fallback."""
    _require_registered_active_user(db, current_user)
    return TelemetryService.get_behavioral_drift(
        db=db,
        user_id=current_user.user_id,
        reference_days=reference_days,
        comparison_days=comparison_days,
        source_filter=source_filter,
    )


@router.get(
    "/recommendations",
    response_model=TelemetryRecommendationsResponse,
    summary="Get explainable behavioural recommendations for authenticated user",
    description=(
        "Generates deterministic, evidence-backed recommendations strictly from the authenticated user's "
        "persisted telemetry and longitudinal drift signals without synthetic fallback."
    ),
)
def get_my_telemetry_recommendations(
    monitoring_days: int = Query(7, ge=4, le=30, description="Recent monitoring window in days"),
    reference_days: int = Query(14, ge=7, le=180, description="Historical reference window for drift checks"),
    source_filter: TelemetrySourceFilter = Query("all", description="Filter by record provenance"),
    current_user: AuthenticatedPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TelemetryRecommendationsResponse:
    """Compute explainable behavioural recommendations strictly for current_user."""
    _require_registered_active_user(db, current_user)
    return TelemetryService.get_behavioral_recommendations(
        db=db,
        user_id=current_user.user_id,
        reference_days=reference_days,
        monitoring_days=monitoring_days,
        source_filter=source_filter,
    )


@router.get(
    "/simulation/baseline",
    response_model=TelemetrySimulationBaselineResponse,
    summary="Get authenticated user's persisted simulation baseline",
    description=(
        "Returns the authenticated user's latest persisted observation parameters and baseline model "
        "predictions without falling back to synthetic personas."
    ),
)
def get_my_simulation_baseline(
    source_filter: TelemetrySourceFilter = Query("all", description="Filter by record provenance"),
    current_user: AuthenticatedPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TelemetrySimulationBaselineResponse:
    """Resolve persisted baseline telemetry strictly for current_user."""
    _require_registered_active_user(db, current_user)
    return TelemetryService.get_simulation_baseline(
        db=db,
        user_id=current_user.user_id,
        source_filter=source_filter,
    )


@router.post(
    "/simulate",
    response_model=TelemetrySimulationResponse,
    dependencies=[Depends(check_rate_limit)],
    summary="Run hypothetical what-if simulation on authenticated user's persisted baseline",
    description=(
        "Executes WhatIfSimulator in retrospective or next-day forecasting mode strictly from "
        "the caller's persisted telemetry without mutating or saving observations."
    ),
)
def run_my_what_if_simulation(
    payload: TelemetrySimulationRequest,
    source_filter: TelemetrySourceFilter = Query("all", description="Filter by record provenance"),
    current_user: AuthenticatedPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TelemetrySimulationResponse:
    """Run hypothetical simulation strictly scoped to current_user without persistence."""
    _require_registered_active_user(db, current_user)
    try:
        return TelemetryService.run_what_if_simulation(
            db=db,
            user_id=current_user.user_id,
            payload=payload,
            source_filter=source_filter,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.get(
    "/checkin/today",
    response_model=DailyCheckinStatusResponse,
    summary="Check whether the user has completed today's daily check-in",
    description="Returns check-in status and sample-vs-personal data counts for the requested date (UTC today by default).",
)
def get_today_checkin_status(
    target_date: Optional[date] = Query(None, description="Optional calendar date (YYYY-MM-DD); defaults to UTC today"),
    current_user: AuthenticatedPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DailyCheckinStatusResponse:
    _require_registered_active_user(db, current_user)
    return TelemetryService.get_checkin_status_for_date(
        db=db,
        user_id=current_user.user_id,
        target_date=target_date,
    )


@router.post(
    "/checkin",
    response_model=TelemetryRecordResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_telemetry_payload_size), Depends(check_telemetry_ingest_rate_limit)],
    summary="Submit a daily check-in entry",
    description="Persists a user-reported daily check-in into behavioural telemetry for analytics and trend tracking.",
)
def submit_daily_checkin(
    payload: DailyCheckinInput,
    current_user: AuthenticatedPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TelemetryRecordResponse:
    _require_registered_active_user(db, current_user)
    try:
        return TelemetryService.create_daily_checkin(
            db=db,
            user_id=current_user.user_id,
            payload=payload,
        )
    except TelemetryConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.put(
    "/checkin/{record_date}",
    response_model=TelemetryRecordResponse,
    dependencies=[Depends(enforce_telemetry_payload_size), Depends(check_telemetry_ingest_rate_limit)],
    summary="Update a daily check-in entry",
    description="Updates an existing day check-in owned by the authenticated caller and marks it user-reported.",
)
def update_daily_checkin(
    record_date: date,
    payload: DailyCheckinInput,
    current_user: AuthenticatedPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TelemetryRecordResponse:
    _require_registered_active_user(db, current_user)
    try:
        return TelemetryService.update_daily_checkin(
            db=db,
            user_id=current_user.user_id,
            rec_date=record_date,
            payload=payload,
        )
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.get(
    "/patterns",
    response_model=PersonalPatternsResponse,
    summary="Get plain-language personal habit patterns",
    description="Computes everyday, non-causal personal patterns strictly from the authenticated user's persisted logs.",
)
def get_my_personal_patterns(
    source_filter: TelemetrySourceFilter = Query("all", description="Filter by record provenance"),
    current_user: AuthenticatedPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PersonalPatternsResponse:
    _require_registered_active_user(db, current_user)
    return TelemetryService.get_personal_patterns(
        db=db,
        user_id=current_user.user_id,
        source_filter=source_filter,
    )


@router.delete(
    "/sample-data",
    response_model=SampleDataDeleteResponse,
    summary="Remove sample data for authenticated user",
    description="Deletes synthetic_demo observations owned by the caller while keeping user-reported check-ins untouched.",
)
def delete_my_sample_data(
    current_user: AuthenticatedPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SampleDataDeleteResponse:
    _require_registered_active_user(db, current_user)
    return TelemetryService.delete_sample_data(
        db=db,
        user_id=current_user.user_id,
    )


@router.get(
    "/behavioural-insights",
    response_model=UserBehaviouralAnalysisResponse,
    summary="Get plain-language Behavioural Insights for normal user workspace",
    description="Translates persisted behavioural trends, correlations, and drift shifts into clear user insights.",
)
def get_my_user_behavioural_insights(
    days: int = Query(30, ge=5, le=365, description="Analysis window in days"),
    source_filter: TelemetrySourceFilter = Query("all", description="Filter by record provenance"),
    current_user: AuthenticatedPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserBehaviouralAnalysisResponse:
    _require_registered_active_user(db, current_user)
    return TelemetryService.get_user_behavioural_analysis(
        db=db,
        user_id=current_user.user_id,
        days=days,
        source_filter=source_filter,
    )


@router.post(
    "/recommendations/{recommendation_id}/status",
    response_model=SuggestionFeedbackResponse,
    summary="Update completion or dismissal status for a suggestion",
    description="Persists whether the authenticated user completed, dismissed, or reopened a personalized suggestion.",
)
def update_my_suggestion_status(
    recommendation_id: str,
    payload: SuggestionFeedbackRequest,
    current_user: AuthenticatedPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SuggestionFeedbackResponse:
    _require_registered_active_user(db, current_user)
    try:
        return TelemetryService.set_recommendation_feedback(
            db=db,
            user_id=current_user.user_id,
            recommendation_id=recommendation_id,
            status_value=payload.status,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.get(
    "/{record_id}",
    response_model=TelemetryRecordResponse,
    summary="Get a single behavioural telemetry record",
    description="Returns one persisted telemetry record owned by the authenticated user.",
)
def get_my_telemetry_record(
    record_id: str,
    current_user: AuthenticatedPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TelemetryRecordResponse:
    """Retrieve one telemetry record strictly verifying ownership by current_user."""
    _require_registered_active_user(db, current_user)
    row = TelemetryService.get_user_telemetry_by_id(
        db=db,
        user_id=current_user.user_id,
        record_id=record_id,
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Telemetry record '{record_id}' was not found.",
        )
    return TelemetryService.to_response(row)
