"""Service layer for persisting, retrieving, and transforming behavioural telemetry."""

from datetime import date, datetime, timedelta, timezone
import hashlib
import math
from typing import Any, List, Literal, Optional, Sequence, Tuple
import uuid

import numpy as np
import pandas as pd
from sqlalchemy import asc, delete, desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agent.models import (
    DataProvenance,
    PersonalizationScope,
    TrainingDataProvenance,
)
from app.api.schemas.telemetry import (
    BehaviouralNarrativeBlock,
    BehaviouralShiftItem,
    DailyCheckinInput,
    DailyCheckinStatusResponse,
    DistractionSummaryItem,
    ForecastPreview,
    PatternInsightItem,
    PersonalPatternsResponse,
    SampleDataDeleteResponse,
    SleepGroupSummary,
    SuggestionFeedbackResponse,
    TelemetryBaselineComparisonItem,
    TelemetryDriftDistributionStats,
    TelemetryDriftFeatureItem,
    TelemetryDriftMethodology,
    TelemetryDriftResponse,
    TelemetryDriftTimelinePoint,
    TelemetryFeatureMetricItem,
    TelemetryIngestResponse,
    TelemetryInsightsDateRange,
    TelemetryInsightsPoint,
    TelemetryInsightsResponse,
    TelemetryInsightsSummary,
    TelemetryRecommendationItem,
    TelemetryRecommendationsResponse,
    TelemetryRecordInput,
    TelemetryRecordResponse,
    TelemetrySimulationBaselineInputs,
    TelemetrySimulationBaselineResponse,
    TelemetrySimulationChangeItem,
    TelemetrySimulationRequest,
    TelemetrySimulationResponse,
    TelemetrySourceFilter,
    UserBehaviouralAnalysisResponse,
    UserInsightPoint,
)
from app.data_pipeline.feature_engineering import engineer_features
from app.data_pipeline.schema import COLUMN_RANGES, PREDICTOR_COLUMNS, RAW_COLUMNS
from app.db.models.suggestion_feedback import SuggestionFeedbackRecord
from app.db.models.telemetry import BehavioralTelemetryRecord
from app.db.models.user import User
from app.ml.drift import (
    FEATURE_METRIC_LABELS,
    DriftDetectionConfig,
    DriftStatus,
    detect_user_drift,
)
from app.ml.recommendations import (
    build_recommendation_disclaimer,
    generate_recommendations as run_rec_engine,
)
from app.ml.simulation import SimulationScenario, SimulationTaskType


class TelemetryConflictError(ValueError):
    """Raised when a conflicting measurement targets an already-recorded user date."""


class TelemetryAccountError(PermissionError):
    """Raised when a telemetry operation targets a missing or inactive user account."""


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _records_match(existing: BehavioralTelemetryRecord, payload: TelemetryRecordInput) -> bool:
    """Return True when re-ingested measurements match an existing record within float tolerance."""
    float_pairs = [
        (existing.sleep_hours, payload.sleep_hours),
        (existing.focus_duration_hours, payload.focus_duration_hours),
        (existing.screen_time_hours, payload.screen_time_hours),
        (existing.task_difficulty_avg, payload.task_difficulty_avg),
        (existing.work_session_duration_hours, payload.work_session_duration_hours),
        (existing.inactivity_duration_hours, payload.inactivity_duration_hours),
        (existing.productivity_score, payload.productivity_score),
    ]
    if any(abs(a - b) > 1e-6 for a, b in float_pairs):
        return False

    return (
        existing.sleep_quality == payload.sleep_quality
        and existing.tasks_planned == payload.tasks_planned
        and existing.tasks_completed == payload.tasks_completed
        and existing.interruption_count == payload.interruption_count
        and existing.mood_score == payload.mood_score
        and existing.perceived_stress == payload.perceived_stress
    )


class TelemetryService:
    """User-scoped persistence and ML pipeline bridge for behavioural telemetry."""

    @staticmethod
    def to_response(record: BehavioralTelemetryRecord) -> TelemetryRecordResponse:
        return TelemetryRecordResponse(
            id=record.id,
            user_id=record.user_id,
            event_id=record.event_id,
            observed_at=_as_utc(record.observed_at),
            record_date=record.record_date,
            sleep_hours=record.sleep_hours,
            sleep_quality=record.sleep_quality,
            focus_duration_hours=record.focus_duration_hours,
            screen_time_hours=record.screen_time_hours,
            tasks_planned=record.tasks_planned,
            tasks_completed=record.tasks_completed,
            task_difficulty_avg=record.task_difficulty_avg,
            work_session_duration_hours=record.work_session_duration_hours,
            inactivity_duration_hours=record.inactivity_duration_hours,
            interruption_count=record.interruption_count,
            mood_score=record.mood_score,
            perceived_stress=record.perceived_stress,
            productivity_score=record.productivity_score,
            data_source=getattr(record, "data_source", None) or "user_reported",
            energy_level=getattr(record, "energy_level", None),
            stress_level_10=getattr(record, "stress_level_10", None),
            mood_label=getattr(record, "mood_label", None),
            breaks_count=getattr(record, "breaks_count", None),
            distractions=getattr(record, "distractions", None),
            notes=getattr(record, "notes", None),
            created_at=_as_utc(record.created_at),
        )

    @staticmethod
    def _default_event_id(user_id: str, rec_date: date) -> str:
        digest = hashlib.sha256(f"{user_id}|{rec_date.isoformat()}".encode("utf-8")).hexdigest()[:32]
        return f"auto_{digest}"

    @staticmethod
    def verify_active_registered_user(db: Session, user_id: str) -> User:
        """Fail closed unless user_id resolves to an existing, active DB User record."""
        db_user = db.get(User, user_id)
        if db_user is None:
            raise TelemetryAccountError(f"User account '{user_id}' was not found.")
        if not db_user.is_active:
            raise TelemetryAccountError("User account is inactive or deactivated.")
        return db_user

    @classmethod
    def _stage_record(
        cls,
        db: Session,
        user_id: str,
        payload: TelemetryRecordInput,
    ) -> Tuple[BehavioralTelemetryRecord, bool]:
        """Validate idempotency and flush one telemetry row within the caller transaction.

        Never calls db.commit() or db.rollback(). Subsequent queries in the same SQLAlchemy
        transaction immediately observe flushed rows even when Session(autoflush=False).
        """
        observed_utc = _as_utc(payload.observed_at)
        rec_date = payload.record_date or observed_utc.date()
        event_id = payload.event_id or cls._default_event_id(user_id, rec_date)

        # 1. Idempotency check by (user_id, event_id)
        existing_event = db.execute(
            select(BehavioralTelemetryRecord).where(
                BehavioralTelemetryRecord.user_id == user_id,
                BehavioralTelemetryRecord.event_id == event_id,
            )
        ).scalar_one_or_none()
        if existing_event is not None:
            if existing_event.record_date != rec_date or not _records_match(existing_event, payload):
                raise TelemetryConflictError(
                    f"Conflicting payload submitted for existing event_id '{event_id}'."
                )
            return existing_event, False

        # 2. Daily uniqueness check by (user_id, record_date)
        existing_date = db.execute(
            select(BehavioralTelemetryRecord).where(
                BehavioralTelemetryRecord.user_id == user_id,
                BehavioralTelemetryRecord.record_date == rec_date,
            )
        ).scalar_one_or_none()
        if existing_date is not None:
            if _records_match(existing_date, payload):
                return existing_date, False
            raise TelemetryConflictError(
                f"A conflicting telemetry record already exists for date '{rec_date.isoformat()}'."
            )

        now = datetime.now(timezone.utc)
        row = BehavioralTelemetryRecord(
            id=f"tel_{uuid.uuid4().hex[:16]}",
            user_id=user_id,
            event_id=event_id,
            observed_at=observed_utc,
            record_date=rec_date,
            sleep_hours=float(payload.sleep_hours),
            sleep_quality=payload.sleep_quality,
            focus_duration_hours=float(payload.focus_duration_hours),
            screen_time_hours=float(payload.screen_time_hours),
            tasks_planned=int(payload.tasks_planned),
            tasks_completed=int(payload.tasks_completed),
            task_difficulty_avg=float(payload.task_difficulty_avg),
            work_session_duration_hours=float(payload.work_session_duration_hours),
            inactivity_duration_hours=float(payload.inactivity_duration_hours),
            interruption_count=int(payload.interruption_count),
            mood_score=payload.mood_score,
            perceived_stress=payload.perceived_stress,
            productivity_score=float(payload.productivity_score),
            data_source=payload.data_source,
            energy_level=payload.energy_level,
            stress_level_10=payload.stress_level_10,
            mood_label=payload.mood_label,
            breaks_count=payload.breaks_count,
            distractions=payload.distractions,
            notes=payload.notes,
            created_at=now,
            updated_at=now,
        )
        db.add(row)
        db.flush()
        return row, True

    @classmethod
    def ingest_record(
        cls,
        db: Session,
        user_id: str,
        payload: TelemetryRecordInput,
        commit: bool = True,
    ) -> Tuple[BehavioralTelemetryRecord, bool]:
        """Persist a single telemetry observation idempotently under the authenticated user.

        When commit=True (default), manages commit/rollback for this single record and
        resolves concurrent identical IntegrityError races idempotently.
        When commit=False, stages with db.flush() only and leaves commit/rollback to caller.
        """
        cls.verify_active_registered_user(db, user_id)

        observed_utc = _as_utc(payload.observed_at)
        rec_date = payload.record_date or observed_utc.date()
        event_id = payload.event_id or cls._default_event_id(user_id, rec_date)

        if not commit:
            return cls._stage_record(db, user_id, payload)

        try:
            row, created = cls._stage_record(db, user_id, payload)
            if created:
                db.commit()
                db.refresh(row)
            return row, created
        except IntegrityError:
            db.rollback()
            # Re-verify user exists/active first (distinguish concurrent deletion from conflict)
            cls.verify_active_registered_user(db, user_id)
            concurrent_row = db.execute(
                select(BehavioralTelemetryRecord).where(
                    BehavioralTelemetryRecord.user_id == user_id,
                    BehavioralTelemetryRecord.event_id == event_id,
                )
            ).scalar_one_or_none()
            if concurrent_row is None:
                concurrent_row = db.execute(
                    select(BehavioralTelemetryRecord).where(
                        BehavioralTelemetryRecord.user_id == user_id,
                        BehavioralTelemetryRecord.record_date == rec_date,
                    )
                ).scalar_one_or_none()
            if (
                concurrent_row is not None
                and concurrent_row.record_date == rec_date
                and _records_match(concurrent_row, payload)
            ):
                return concurrent_row, False
            raise TelemetryConflictError(
                f"Conflicting telemetry event for date '{rec_date.isoformat()}' or event_id '{event_id}'."
            )
        except Exception:
            db.rollback()
            raise

    @classmethod
    def ingest_batch(
        cls,
        db: Session,
        user_id: str,
        payloads: Sequence[TelemetryRecordInput],
        commit: bool = True,
    ) -> Tuple[List[TelemetryIngestResponse], int, int]:
        """Atomically ingest a validated batch of telemetry observations in one transaction.

        Batch Semantics:
        - All records valid/non-conflicting: stages each record with db.flush() and commits
          once at the end of the batch (when commit=True).
        - Identical existing or intra-batch duplicate records: preserves idempotent duplicate
          responses (status="duplicate", deduplicated=True) without duplicating rows.
        - Any conflict or database error anywhere in the batch: rolls back the entire batch
          transaction so zero new records from the batch are persisted.
        - Concurrent identical batch races: rolls back cleanly on IntegrityError and retries
          idempotent resolution once against the winning committed state.
        """
        cls.verify_active_registered_user(db, user_id)

        max_attempts = 2 if commit else 1
        for attempt in range(max_attempts):
            staged_rows: List[Tuple[BehavioralTelemetryRecord, bool]] = []
            try:
                for item in payloads:
                    row, created = cls._stage_record(db, user_id, item)
                    staged_rows.append((row, created))

                if commit:
                    db.commit()
                    for row, created in staged_rows:
                        if created:
                            db.refresh(row)

                results: List[TelemetryIngestResponse] = []
                ingested_count = 0
                duplicate_count = 0
                for row, created in staged_rows:
                    if created:
                        ingested_count += 1
                    else:
                        duplicate_count += 1
                    results.append(
                        TelemetryIngestResponse(
                            status="created" if created else "duplicate",
                            deduplicated=not created,
                            record=cls.to_response(row),
                        )
                    )
                return results, ingested_count, duplicate_count
            except IntegrityError:
                if not commit:
                    raise
                db.rollback()
                # Ensure deleted/inactive account is not misclassified as 409 conflict
                cls.verify_active_registered_user(db, user_id)
                if attempt + 1 < max_attempts:
                    continue
                raise TelemetryConflictError(
                    "Concurrent conflicting telemetry submission detected during batch ingestion."
                )
            except Exception:
                if commit:
                    db.rollback()
                raise

        raise TelemetryConflictError("Batch ingestion failed due to concurrent conflict.")

    @staticmethod
    def get_user_source_counts(db: Session, user_id: str) -> Tuple[int, int]:
        """Return (user_reported_count, synthetic_demo_count) strictly for user_id."""
        rows = db.execute(
            select(BehavioralTelemetryRecord.data_source, func.count())
            .where(BehavioralTelemetryRecord.user_id == user_id)
            .group_by(BehavioralTelemetryRecord.data_source)
        ).all()
        counts = {str(src or "user_reported"): int(cnt) for src, cnt in rows}
        return counts.get("user_reported", 0), counts.get("synthetic_demo", 0)

    @staticmethod
    def _resolve_provenance(sources: Sequence[str]) -> str:
        distinct = {str(s) for s in sources if s}
        if not distinct:
            return DataProvenance.UNKNOWN.value
        if distinct == {"user_reported"}:
            return DataProvenance.REAL_USER_TELEMETRY.value
        if distinct == {"synthetic_demo"}:
            return DataProvenance.SYNTHETIC_DEMO_TELEMETRY.value
        return DataProvenance.MIXED.value

    @classmethod
    def _get_scoped_provenance(
        cls,
        db: Session,
        user_id: str,
        source_filter: TelemetrySourceFilter = "all",
    ) -> Tuple[str, int, int]:
        user_cnt, synth_cnt = cls.get_user_source_counts(db, user_id)
        if source_filter == "user_reported":
            active = ["user_reported"] if user_cnt > 0 else []
        elif source_filter == "synthetic_demo":
            active = ["synthetic_demo"] if synth_cnt > 0 else []
        else:
            active = []
            if user_cnt > 0:
                active.append("user_reported")
            if synth_cnt > 0:
                active.append("synthetic_demo")
        return cls._resolve_provenance(active), user_cnt, synth_cnt

    @staticmethod
    def list_user_telemetry(
        db: Session,
        user_id: str,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        limit: int = 30,
        offset: int = 0,
        order: Literal["asc", "desc"] = "asc",
        source_filter: TelemetrySourceFilter = "all",
    ) -> Tuple[List[BehavioralTelemetryRecord], int]:
        """Retrieve user-owned telemetry records chronologically within optional date bounds."""
        filters = [BehavioralTelemetryRecord.user_id == user_id]
        if start_date is not None:
            filters.append(BehavioralTelemetryRecord.record_date >= start_date)
        if end_date is not None:
            filters.append(BehavioralTelemetryRecord.record_date <= end_date)
        if source_filter in ("user_reported", "synthetic_demo"):
            filters.append(BehavioralTelemetryRecord.data_source == source_filter)

        total = db.scalar(select(func.count()).select_from(BehavioralTelemetryRecord).where(*filters)) or 0

        sort_dir = asc if order == "asc" else desc
        stmt = (
            select(BehavioralTelemetryRecord)
            .where(*filters)
            .order_by(sort_dir(BehavioralTelemetryRecord.record_date), sort_dir(BehavioralTelemetryRecord.observed_at))
            .limit(limit)
            .offset(offset)
        )
        records = list(db.scalars(stmt).all())
        return records, total

    @staticmethod
    def get_user_telemetry_by_id(
        db: Session,
        user_id: str,
        record_id: str,
    ) -> Optional[BehavioralTelemetryRecord]:
        """Retrieve one telemetry record strictly verifying ownership by user_id."""
        stmt = select(BehavioralTelemetryRecord).where(
            BehavioralTelemetryRecord.id == record_id,
            BehavioralTelemetryRecord.user_id == user_id,
        )
        return db.execute(stmt).scalar_one_or_none()

    @staticmethod
    def get_user_telemetry_dataframe(
        db: Session,
        user_id: str,
        include_engineered: bool = False,
        source_filter: TelemetrySourceFilter = "all",
    ) -> pd.DataFrame:
        """Load persisted telemetry strictly for user_id into pipeline DataFrame format."""
        filters = [BehavioralTelemetryRecord.user_id == user_id]
        if source_filter in ("user_reported", "synthetic_demo"):
            filters.append(BehavioralTelemetryRecord.data_source == source_filter)
        stmt = (
            select(BehavioralTelemetryRecord)
            .where(*filters)
            .order_by(
                asc(BehavioralTelemetryRecord.record_date),
                asc(BehavioralTelemetryRecord.observed_at),
            )
        )
        rows = list(db.scalars(stmt).all())
        if not rows:
            return pd.DataFrame(columns=RAW_COLUMNS)

        records = [
            {
                "user_id": r.user_id,
                "record_date": r.record_date.isoformat(),
                "sleep_hours": float(r.sleep_hours),
                "sleep_quality": float(r.sleep_quality) if r.sleep_quality is not None else np.nan,
                "focus_duration_hours": float(r.focus_duration_hours),
                "screen_time_hours": float(r.screen_time_hours),
                "tasks_planned": int(r.tasks_planned),
                "tasks_completed": int(r.tasks_completed),
                "task_difficulty_avg": float(r.task_difficulty_avg),
                "work_session_duration_hours": float(r.work_session_duration_hours),
                "inactivity_duration_hours": float(r.inactivity_duration_hours),
                "interruption_count": int(r.interruption_count),
                "mood_score": float(r.mood_score) if r.mood_score is not None else np.nan,
                "perceived_stress": float(r.perceived_stress) if r.perceived_stress is not None else np.nan,
                "productivity_score": float(r.productivity_score),
            }
            for r in rows
        ]
        raw_df = pd.DataFrame(records, columns=RAW_COLUMNS)
        if include_engineered:
            return engineer_features(raw_df, include_target_derived=False)
        return raw_df

    @staticmethod
    def _finite_float(value: Any, decimals: int = 2) -> Optional[float]:
        if value is None or isinstance(value, bool):
            return None
        try:
            num = float(value)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(num):
            return None
        return round(num, decimals)

    @staticmethod
    def _finite_int(value: Any) -> Optional[int]:
        if value is None or isinstance(value, bool):
            return None
        try:
            num = float(value)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(num):
            return None
        return int(round(num))

    @classmethod
    def _col_stats(
        cls,
        df: pd.DataFrame,
        col: str,
        decimals: int = 2,
    ) -> Tuple[Optional[float], Optional[float], int]:
        if df.empty or col not in df.columns:
            return None, None, 0
        series = pd.to_numeric(df[col], errors="coerce").dropna()
        count = int(len(series))
        if count == 0:
            return None, None, 0
        mean_val = cls._finite_float(series.mean(), decimals)
        std_val = cls._finite_float(series.std(ddof=1), decimals) if count >= 2 else None
        return mean_val, std_val, count

    @classmethod
    def get_behavioral_insights(
        cls,
        db: Session,
        user_id: str,
        days: int = 14,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        source_filter: TelemetrySourceFilter = "all",
    ) -> TelemetryInsightsResponse:
        """Compute period-scoped behavioural insights strictly from authenticated DB telemetry."""
        data_provenance, user_cnt, synth_cnt = cls._get_scoped_provenance(db, user_id, source_filter)
        df_eng = cls.get_user_telemetry_dataframe(
            db,
            user_id,
            include_engineered=True,
            source_filter=source_filter,
        )
        total_records = int(len(df_eng))

        if total_records == 0:
            return TelemetryInsightsResponse(
                user_id=user_id,
                has_data=False,
                data_source=DataProvenance.UNKNOWN.value,
                user_reported_count=user_cnt,
                synthetic_demo_count=synth_cnt,
                window_days_requested=days,
                records_analyzed=0,
                total_available_records=0,
                date_range=None,
                available_date_range=None,
                data_completeness=0.0,
                summary=None,
                series=[],
                baseline_comparison=[],
                feature_metrics=[],
                empirical_findings=[],
                limitations=(
                    "No persisted behavioural telemetry records were found for this account. "
                    "Ingest daily behavioural observations to inspect longitudinal insights."
                ),
            )

        parsed_dates = pd.to_datetime(df_eng["record_date"], errors="coerce").dt.date
        df_eng = df_eng.assign(_parsed_date=parsed_dates).dropna(subset=["_parsed_date"])
        df_eng = df_eng.sort_values("_parsed_date").reset_index(drop=True)
        avail_start: date = df_eng["_parsed_date"].iloc[0]
        avail_end: date = df_eng["_parsed_date"].iloc[-1]
        avail_range = TelemetryInsightsDateRange(start=avail_start, end=avail_end)

        if start_date is not None or end_date is not None:
            win_start = start_date or avail_start
            win_end = end_date or avail_end
            requested_days = max(1, (win_end - win_start).days + 1)
        else:
            win_end = avail_end
            win_start = avail_end - timedelta(days=max(1, days) - 1)
            requested_days = max(1, days)

        period_df = df_eng[(df_eng["_parsed_date"] >= win_start) & (df_eng["_parsed_date"] <= win_end)].copy()
        records_analyzed = int(len(period_df))

        if records_analyzed == 0:
            return TelemetryInsightsResponse(
                user_id=user_id,
                has_data=False,
                data_source=DataProvenance.UNKNOWN.value,
                user_reported_count=user_cnt,
                synthetic_demo_count=synth_cnt,
                window_days_requested=requested_days,
                records_analyzed=0,
                total_available_records=total_records,
                date_range=TelemetryInsightsDateRange(start=win_start, end=win_end),
                available_date_range=avail_range,
                data_completeness=0.0,
                summary=None,
                series=[],
                baseline_comparison=[],
                feature_metrics=[],
                empirical_findings=[],
                limitations=(
                    f"No persisted behavioural telemetry records matched the selected period "
                    f"({win_start.isoformat()} to {win_end.isoformat()})."
                ),
            )

        # Anchor 30-day personal baseline window up to win_end using strictly this user's records
        baseline_start = win_end - timedelta(days=29)
        baseline_df = df_eng[
            (df_eng["_parsed_date"] >= baseline_start) & (df_eng["_parsed_date"] <= win_end)
        ]

        series: List[TelemetryInsightsPoint] = []
        for _, row in period_df.iterrows():
            series.append(
                TelemetryInsightsPoint(
                    record_date=row["_parsed_date"],
                    sleep_hours=float(row["sleep_hours"]),
                    sleep_quality=cls._finite_int(row.get("sleep_quality")),
                    focus_duration_hours=float(row["focus_duration_hours"]),
                    screen_time_hours=float(row["screen_time_hours"]),
                    tasks_planned=int(row["tasks_planned"]),
                    tasks_completed=int(row["tasks_completed"]),
                    work_session_duration_hours=float(row["work_session_duration_hours"]),
                    inactivity_duration_hours=float(row["inactivity_duration_hours"]),
                    interruption_count=int(row["interruption_count"]),
                    mood_score=cls._finite_int(row.get("mood_score")),
                    perceived_stress=cls._finite_int(row.get("perceived_stress")),
                    productivity_score=float(row["productivity_score"]),
                    task_completion_rate=cls._finite_float(row.get("task_completion_rate"), 4),
                    work_session_utilization=cls._finite_float(row.get("work_session_utilization"), 4),
                    inactivity_ratio=cls._finite_float(row.get("inactivity_ratio"), 4),
                    rolling_focus_std_7d=cls._finite_float(row.get("rolling_focus_std_7d"), 4),
                    work_session_frequency_7d=cls._finite_float(row.get("work_session_frequency_7d"), 4),
                )
            )

        p_focus, p_focus_std, n_focus = cls._col_stats(period_df, "focus_duration_hours", 2)
        p_session, p_session_std, n_session = cls._col_stats(period_df, "work_session_duration_hours", 2)
        p_sleep, p_sleep_std, n_sleep = cls._col_stats(period_df, "sleep_hours", 2)
        p_screen, p_screen_std, n_screen = cls._col_stats(period_df, "screen_time_hours", 2)
        p_interr, p_interr_std, n_interr = cls._col_stats(period_df, "interruption_count", 2)
        p_inact, _, _ = cls._col_stats(period_df, "inactivity_duration_hours", 2)
        p_comp, _, _ = cls._col_stats(period_df, "task_completion_rate", 3)
        p_util, _, _ = cls._col_stats(period_df, "work_session_utilization", 3)
        p_prod, p_prod_std, n_prod = cls._col_stats(period_df, "productivity_score", 2)
        p_mood, _, _ = cls._col_stats(period_df, "mood_score", 2)
        p_stress, _, _ = cls._col_stats(period_df, "perceived_stress", 2)
        p_sq, _, _ = cls._col_stats(period_df, "sleep_quality", 2)

        b_focus, _, _ = cls._col_stats(baseline_df, "focus_duration_hours", 2)
        b_session, _, _ = cls._col_stats(baseline_df, "work_session_duration_hours", 2)
        b_sleep, _, _ = cls._col_stats(baseline_df, "sleep_hours", 2)
        b_screen, _, _ = cls._col_stats(baseline_df, "screen_time_hours", 2)
        b_interr, _, _ = cls._col_stats(baseline_df, "interruption_count", 2)
        b_prod, _, _ = cls._col_stats(baseline_df, "productivity_score", 2)

        summary = TelemetryInsightsSummary(
            focus_duration_hours=p_focus,
            work_session_duration_hours=p_session,
            sleep_hours=p_sleep,
            screen_time_hours=p_screen,
            interruption_count=p_interr,
            inactivity_duration_hours=p_inact,
            task_completion_rate=p_comp,
            work_session_utilization=p_util,
            productivity_score=p_prod,
            mood_score=p_mood,
            perceived_stress=p_stress,
            sleep_quality=p_sq,
        )

        baseline_comparison = [
            TelemetryBaselineComparisonItem(
                metric="Focus Duration (h)", unit="hours/day", baseline=b_focus, recent=p_focus
            ),
            TelemetryBaselineComparisonItem(
                metric="Work Session (h)", unit="hours/day", baseline=b_session, recent=p_session
            ),
            TelemetryBaselineComparisonItem(
                metric="Sleep Recovery (h)", unit="hours/day", baseline=b_sleep, recent=p_sleep
            ),
            TelemetryBaselineComparisonItem(
                metric="Screen Exposure (h)", unit="hours/day", baseline=b_screen, recent=p_screen
            ),
        ]

        def _classify_status(base_val: Optional[float], cur_val: Optional[float], n: int) -> str:
            if n < 2 or cur_val is None or base_val is None:
                return "INSUFFICIENT_SAMPLES"
            tol = max(abs(base_val) * 0.08, 0.1)
            if abs(cur_val - base_val) <= tol:
                return "STABLE_VS_BASELINE"
            return "ABOVE_BASELINE" if cur_val > base_val else "BELOW_BASELINE"

        feature_metrics = [
            TelemetryFeatureMetricItem(
                key="focus_duration_hours",
                label="Daily Focus Duration",
                baseline_mean=b_focus,
                period_mean=p_focus,
                observed_std=p_focus_std,
                unit="hours/day",
                signal_status=_classify_status(b_focus, p_focus, n_focus),
                sample_count=n_focus,
            ),
            TelemetryFeatureMetricItem(
                key="work_session_duration_hours",
                label="Work Session Duration",
                baseline_mean=b_session,
                period_mean=p_session,
                observed_std=p_session_std,
                unit="hours/day",
                signal_status=_classify_status(b_session, p_session, n_session),
                sample_count=n_session,
            ),
            TelemetryFeatureMetricItem(
                key="sleep_hours",
                label="Nocturnal Sleep Recovery",
                baseline_mean=b_sleep,
                period_mean=p_sleep,
                observed_std=p_sleep_std,
                unit="hours/day",
                signal_status=_classify_status(b_sleep, p_sleep, n_sleep),
                sample_count=n_sleep,
            ),
            TelemetryFeatureMetricItem(
                key="interruption_count",
                label="Interruption Context Switches",
                baseline_mean=b_interr,
                period_mean=p_interr,
                observed_std=p_interr_std,
                unit="events/day",
                signal_status=_classify_status(b_interr, p_interr, n_interr),
                sample_count=n_interr,
            ),
            TelemetryFeatureMetricItem(
                key="screen_time_hours",
                label="Daily Screen Exposure",
                baseline_mean=b_screen,
                period_mean=p_screen,
                observed_std=p_screen_std,
                unit="hours/day",
                signal_status=_classify_status(b_screen, p_screen, n_screen),
                sample_count=n_screen,
            ),
            TelemetryFeatureMetricItem(
                key="productivity_score",
                label="Observed Productivity Score",
                baseline_mean=b_prod,
                period_mean=p_prod,
                observed_std=p_prod_std,
                unit="pts",
                signal_status=_classify_status(b_prod, p_prod, n_prod),
                sample_count=n_prod,
            ),
        ]

        obs_start: date = period_df["_parsed_date"].iloc[0]
        obs_end: date = period_df["_parsed_date"].iloc[-1]
        completeness = round(min(1.0, records_analyzed / max(requested_days, 1)), 3)

        findings = [
            (
                f"Analyzed {records_analyzed} persisted observation(s) from {obs_start.isoformat()} to "
                f"{obs_end.isoformat()} ({round(completeness * 100, 1)}% coverage of {requested_days}-day window)."
            ),
        ]
        if p_focus is not None and p_session is not None:
            util_note = f" ({round(p_util * 100, 1)}% session utilization)" if p_util is not None else ""
            findings.append(
                f"Daily focus duration averaged {p_focus:.2f} hours across {p_session:.2f} hours of recorded work sessions{util_note}."
            )
        if p_sleep is not None:
            findings.append(f"Recorded nocturnal sleep averaged {p_sleep:.2f} hours/day over the selected period.")
        if p_interr is not None and p_prod is not None:
            findings.append(
                f"Interruptions averaged {p_interr:.1f}/day with mean recorded productivity score {p_prod:.1f} pts."
            )

        return TelemetryInsightsResponse(
            user_id=user_id,
            has_data=True,
            data_source=data_provenance,
            user_reported_count=user_cnt,
            synthetic_demo_count=synth_cnt,
            window_days_requested=requested_days,
            records_analyzed=records_analyzed,
            total_available_records=total_records,
            date_range=TelemetryInsightsDateRange(start=obs_start, end=obs_end),
            available_date_range=avail_range,
            data_completeness=completeness,
            summary=summary,
            series=series,
            baseline_comparison=baseline_comparison,
            feature_metrics=feature_metrics,
            empirical_findings=findings,
            limitations=(
                "Descriptive analytics computed strictly from your persisted behavioural telemetry records; "
                "findings are observational and non-clinical."
            ),
        )

    @classmethod
    def get_behavioral_drift(
        cls,
        db: Session,
        user_id: str,
        reference_days: int = 14,
        comparison_days: int = 7,
        source_filter: TelemetrySourceFilter = "all",
    ) -> TelemetryDriftResponse:
        """Run backend longitudinal drift analysis strictly from authenticated DB telemetry."""
        cfg = DriftDetectionConfig(
            reference_window_days=reference_days,
            comparison_window_days=comparison_days,
        )
        methodology = TelemetryDriftMethodology(
            hypothesis_test="Two-sided Mann-Whitney U (non-parametric rank-sum test)",
            multiple_testing_correction="Benjamini-Hochberg FDR step-up procedure",
            effect_size_metric="Cohen's d (standardized mean difference)",
            divergence_metrics=["Population Stability Index (PSI)", "Wasserstein-1 Distance"],
            significance_alpha=cfg.significance_alpha,
            moderate_effect_threshold=cfg.moderate_effect_threshold,
            strong_effect_threshold=cfg.strong_effect_threshold,
            psi_moderate_threshold=cfg.psi_moderate_threshold,
            psi_strong_threshold=cfg.psi_strong_threshold,
            min_reference_samples=cfg.min_reference_samples,
            min_comparison_samples=cfg.min_comparison_samples,
        )

        data_provenance, user_cnt, synth_cnt = cls._get_scoped_provenance(db, user_id, source_filter)
        df_eng = cls.get_user_telemetry_dataframe(
            db,
            user_id,
            include_engineered=True,
            source_filter=source_filter,
        )
        total_records = int(len(df_eng))

        if total_records == 0:
            return TelemetryDriftResponse(
                user_id=user_id,
                has_data=False,
                data_source=DataProvenance.UNKNOWN.value,
                user_reported_count=user_cnt,
                synthetic_demo_count=synth_cnt,
                evaluation_date=None,
                available_date_range=None,
                total_available_records=0,
                reference_window_days=reference_days,
                comparison_window_days=comparison_days,
                reference_window=None,
                comparison_window=None,
                reference_sample_count=0,
                comparison_sample_count=0,
                overall_status=DriftStatus.INSUFFICIENT_DATA.value,
                evaluated_features_count=0,
                drifted_features_count=0,
                strong_drift_features=[],
                tentative_drift_features=[],
                insufficient_data_features=[],
                methodology=methodology,
                feature_results=[],
                longitudinal_windows=[],
                summary_narrative=(
                    "No persisted behavioural telemetry records are stored for this account yet."
                ),
                limitations=(
                    f"Drift evaluation requires at least {cfg.min_reference_samples} reference observations "
                    f"and {cfg.min_comparison_samples} recent comparison observations. Ingest daily observations first."
                ),
            )

        parsed_dates = pd.to_datetime(df_eng["record_date"], errors="coerce").dt.date
        df_eng = df_eng.assign(_parsed_date=parsed_dates).dropna(subset=["_parsed_date"])
        df_eng = df_eng.sort_values("_parsed_date").reset_index(drop=True)
        avail_start: date = df_eng["_parsed_date"].iloc[0]
        avail_end: date = df_eng["_parsed_date"].iloc[-1]
        avail_range = TelemetryInsightsDateRange(start=avail_start, end=avail_end)

        report = detect_user_drift(
            user_df=df_eng,
            evaluation_date=avail_end.isoformat(),
            config=cfg,
        )

        ref_start = date.fromisoformat(report.reference_start_date)
        ref_end = date.fromisoformat(report.reference_end_date)
        cmp_start = date.fromisoformat(report.comparison_start_date)
        cmp_end = date.fromisoformat(report.comparison_end_date)

        ref_df = df_eng[(df_eng["_parsed_date"] >= ref_start) & (df_eng["_parsed_date"] <= ref_end)]
        cmp_df = df_eng[(df_eng["_parsed_date"] >= cmp_start) & (df_eng["_parsed_date"] <= cmp_end)]
        ref_sample_count = int(len(ref_df))
        cmp_sample_count = int(len(cmp_df))

        def _parse_label_and_unit(raw_label: str, feat_name: str) -> Tuple[str, str]:
            if "(" in raw_label and raw_label.endswith(")"):
                title_part, unit_part = raw_label.rsplit("(", 1)
                return title_part.strip(), unit_part[:-1].strip()
            return raw_label or feat_name, ""

        feature_items: List[TelemetryDriftFeatureItem] = []
        for feat_name, res in report.feature_results.items():
            raw_label = FEATURE_METRIC_LABELS.get(feat_name, feat_name.replace("_", " ").title())
            clean_label, unit = _parse_label_and_unit(raw_label, feat_name)

            ref_stat = (
                TelemetryDriftDistributionStats(
                    count=res.reference_summary.count,
                    mean=cls._finite_float(res.reference_summary.mean, 3),
                    std=cls._finite_float(res.reference_summary.std, 3),
                    median=cls._finite_float(res.reference_summary.median, 3),
                )
                if res.reference_summary is not None
                else None
            )
            cmp_stat = (
                TelemetryDriftDistributionStats(
                    count=res.comparison_summary.count,
                    mean=cls._finite_float(res.comparison_summary.mean, 3),
                    std=cls._finite_float(res.comparison_summary.std, 3),
                    median=cls._finite_float(res.comparison_summary.median, 3),
                )
                if res.comparison_summary is not None
                else None
            )

            is_insufficient = res.status == DriftStatus.INSUFFICIENT_DATA
            change_pct: Optional[float] = None
            if (
                not is_insufficient
                and res.reference_summary is not None
                and res.comparison_summary is not None
                and abs(res.reference_summary.mean) > 1e-6
            ):
                change_pct = cls._finite_float(
                    ((res.comparison_summary.mean - res.reference_summary.mean) / abs(res.reference_summary.mean)) * 100.0,
                    1,
                )

            feature_items.append(
                TelemetryDriftFeatureItem(
                    feature=feat_name,
                    label=clean_label,
                    unit=unit,
                    status=res.status.value,
                    direction=res.direction.value,
                    reference_summary=ref_stat,
                    comparison_summary=cmp_stat,
                    mean_difference=None if is_insufficient else cls._finite_float(res.mean_difference, 3),
                    median_difference=None if is_insufficient else cls._finite_float(res.median_difference, 3),
                    change_pct=change_pct,
                    cohens_d=None if is_insufficient else cls._finite_float(res.cohens_d, 3),
                    wasserstein_distance=None if is_insufficient else cls._finite_float(res.wasserstein_distance, 3),
                    psi=None if is_insufficient else cls._finite_float(res.psi, 3),
                    p_value_raw=None if is_insufficient else cls._finite_float(res.p_value_raw, 5),
                    p_value_adjusted=None if is_insufficient else cls._finite_float(res.p_value_adjusted, 5),
                    is_statistically_significant=False if is_insufficient else bool(res.is_statistically_significant),
                    is_practically_meaningful=False if is_insufficient else bool(res.is_practically_meaningful),
                    rationale=res.rationale,
                )
            )

        # Build empirical non-overlapping longitudinal windows from persisted telemetry (oldest -> newest)
        longitudinal_windows: List[TelemetryDriftTimelinePoint] = []
        bucket_days = max(7, min(14, comparison_days))
        cursor_end = avail_end
        raw_buckets: List[TelemetryDriftTimelinePoint] = []
        for _ in range(6):
            bucket_start = cursor_end - timedelta(days=bucket_days - 1)
            slice_df = df_eng[(df_eng["_parsed_date"] >= bucket_start) & (df_eng["_parsed_date"] <= cursor_end)]
            if not slice_df.empty:
                avg_focus, _, _ = cls._col_stats(slice_df, "focus_duration_hours", 2)
                avg_prod, prod_std, _ = cls._col_stats(slice_df, "productivity_score", 2)
                avg_comp, _, _ = cls._col_stats(slice_df, "task_completion_rate", 3)
                raw_buckets.append(
                    TelemetryDriftTimelinePoint(
                        window_start=bucket_start,
                        window_end=cursor_end,
                        label=f"{bucket_start.strftime('%m-%d')}..{cursor_end.strftime('%m-%d')}",
                        sample_count=int(len(slice_df)),
                        avg_focus_hours=avg_focus,
                        avg_productivity_score=avg_prod,
                        productivity_std=prod_std,
                        mean_completion_rate=avg_comp,
                    )
                )
            cursor_end = bucket_start - timedelta(days=1)
            if cursor_end < avail_start:
                break
        longitudinal_windows = list(reversed(raw_buckets))

        if report.overall_status == DriftStatus.INSUFFICIENT_DATA:
            narrative = (
                f"Insufficient historical data for reliable drift comparison: found {ref_sample_count} observation(s) "
                f"in the {reference_days}-day reference window ({ref_start.isoformat()} to {ref_end.isoformat()}, "
                f"minimum {cfg.min_reference_samples}) and {cmp_sample_count} observation(s) in the {comparison_days}-day "
                f"comparison window ({cmp_start.isoformat()} to {cmp_end.isoformat()}, minimum {cfg.min_comparison_samples})."
            )
        else:
            narrative = report.summary_narrative

        limitations = (
            "Distribution comparisons use non-parametric two-sided Mann-Whitney U tests with "
            f"Benjamini-Hochberg FDR correction (alpha={cfg.significance_alpha}), Cohen's d, PSI, and Wasserstein distance "
            f"strictly across your persisted telemetry ({avail_start.isoformat()} to {avail_end.isoformat()}). "
            "Findings describe observational work-pattern shifts and do not constitute clinical or diagnostic assessments."
        )

        return TelemetryDriftResponse(
            user_id=user_id,
            has_data=True,
            data_source=data_provenance,
            user_reported_count=user_cnt,
            synthetic_demo_count=synth_cnt,
            evaluation_date=avail_end,
            available_date_range=avail_range,
            total_available_records=total_records,
            reference_window_days=reference_days,
            comparison_window_days=comparison_days,
            reference_window=TelemetryInsightsDateRange(start=ref_start, end=ref_end),
            comparison_window=TelemetryInsightsDateRange(start=cmp_start, end=cmp_end),
            reference_sample_count=ref_sample_count,
            comparison_sample_count=cmp_sample_count,
            overall_status=report.overall_status.value,
            evaluated_features_count=len(feature_items),
            drifted_features_count=report.drifted_features_count,
            strong_drift_features=list(report.strong_drift_features),
            tentative_drift_features=list(report.tentative_drift_features),
            insufficient_data_features=list(report.insufficient_data_features),
            methodology=methodology,
            feature_results=feature_items,
            longitudinal_windows=longitudinal_windows,
            summary_narrative=narrative,
            limitations=limitations,
        )

    @classmethod
    def get_behavioral_recommendations(
        cls,
        db: Session,
        user_id: str,
        reference_days: int = 14,
        monitoring_days: int = 7,
        min_monitoring_days: int = 4,
        source_filter: TelemetrySourceFilter = "all",
    ) -> TelemetryRecommendationsResponse:
        """Generate explainable behavioural recommendations strictly from authenticated DB telemetry."""
        methodology_desc = (
            "Deterministic rule-based heuristic analysis paired with Mann-Whitney U and Benjamini-Hochberg FDR "
            "drift checks across your personal observations only (not an individually ML-trained or peer-clustered model)."
        )

        def _sanitize_evidence(raw: Any) -> dict[str, Any]:
            if not isinstance(raw, dict):
                return {}
            clean: dict[str, Any] = {}
            for k, v in raw.items():
                if v is None or isinstance(v, (bool, str, int)):
                    clean[str(k)] = v
                elif isinstance(v, float):
                    clean[str(k)] = cls._finite_float(v, 3)
                elif isinstance(v, (np.integer,)):
                    clean[str(k)] = int(v)
                elif isinstance(v, (np.floating,)):
                    clean[str(k)] = cls._finite_float(float(v), 3)
                else:
                    clean[str(k)] = str(v)
            return clean

        def _priority_label(score: float) -> Literal["HIGH", "MODERATE", "NORMAL"]:
            if score >= 0.70:
                return "HIGH"
            if score >= 0.45:
                return "MODERATE"
            return "NORMAL"

        data_provenance, user_cnt, synth_cnt = cls._get_scoped_provenance(db, user_id, source_filter)
        df_eng = cls.get_user_telemetry_dataframe(
            db,
            user_id,
            include_engineered=True,
            source_filter=source_filter,
        )
        total_records = int(len(df_eng))

        if total_records == 0:
            return TelemetryRecommendationsResponse(
                user_id=user_id,
                has_data=False,
                insufficient_data=True,
                data_source=DataProvenance.UNKNOWN.value,
                user_reported_count=user_cnt,
                synthetic_demo_count=synth_cnt,
                training_data_source=TrainingDataProvenance.NOT_APPLICABLE.value,
                personalization_scope=PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
                evaluation_date=None,
                available_date_range=None,
                monitoring_window=None,
                monitoring_window_days=monitoring_days,
                min_monitoring_days=min_monitoring_days,
                observations_in_window=0,
                total_available_records=0,
                completeness_ratio=0.0,
                rules_evaluated=[],
                rules_triggered=[],
                recommendations=[],
                methodology=methodology_desc,
                disclaimer=build_recommendation_disclaimer(DataProvenance.UNKNOWN.value),
                limitations=(
                    f"No persisted behavioural telemetry records exist for this account yet. "
                    f"At least {min_monitoring_days} observations inside a {monitoring_days}-day window are required."
                ),
            )

        parsed_dates = pd.to_datetime(df_eng["record_date"], errors="coerce").dt.date
        df_eng = df_eng.assign(_parsed_date=parsed_dates).dropna(subset=["_parsed_date"])
        df_eng = df_eng.sort_values("_parsed_date").reset_index(drop=True)
        avail_start: date = df_eng["_parsed_date"].iloc[0]
        avail_end: date = df_eng["_parsed_date"].iloc[-1]
        avail_range = TelemetryInsightsDateRange(start=avail_start, end=avail_end)

        drift_cfg = DriftDetectionConfig(
            reference_window_days=reference_days,
            comparison_window_days=monitoring_days,
        )
        drift_report = detect_user_drift(
            user_df=df_eng,
            evaluation_date=avail_end.isoformat(),
            config=drift_cfg,
        )

        rec_report = run_rec_engine(
            user_telemetry_df=df_eng,
            evaluation_date=avail_end.isoformat(),
            user_drift_report=drift_report,
            cluster_profile=None,
            min_monitoring_days=min_monitoring_days,
            monitoring_window_days=monitoring_days,
            data_source=data_provenance,
        )

        audit = rec_report.audit_summary if isinstance(rec_report.audit_summary, dict) else {}
        win_bounds = audit.get("monitoring_window")
        mon_window: Optional[TelemetryInsightsDateRange] = None
        if isinstance(win_bounds, list) and len(win_bounds) == 2:
            try:
                mon_window = TelemetryInsightsDateRange(
                    start=date.fromisoformat(str(win_bounds[0])),
                    end=date.fromisoformat(str(win_bounds[1])),
                )
            except ValueError:
                mon_window = None

        obs_count = int(audit.get("observations_count", 0))
        completeness = cls._finite_float(audit.get("completeness_ratio", 0.0), 4) or 0.0
        rules_evaluated = [str(r) for r in audit.get("rules_evaluated", [])]
        rules_triggered = [str(r) for r in audit.get("rules_triggered", [])]

        feedback_rows = db.scalars(
            select(SuggestionFeedbackRecord).where(SuggestionFeedbackRecord.user_id == user_id)
        ).all()
        feedback_map = {
            str(fb.recommendation_id): fb.status
            for fb in feedback_rows
            if fb.status in ("active", "completed", "dismissed")
        }

        items: List[TelemetryRecommendationItem] = []
        for r in rec_report.recommendations:
            score = cls._finite_float(r.priority_score, 4) or 0.0
            items.append(
                TelemetryRecommendationItem(
                    recommendation_id=r.recommendation_id,
                    title=r.title,
                    category=r.category.value,
                    priority_label=_priority_label(score),
                    priority_score=score,
                    confidence=r.confidence.value,
                    explanation=r.explanation,
                    observed_evidence=_sanitize_evidence(r.observed_evidence),
                    proposed_action=r.proposed_action,
                    rationale=r.rationale,
                    expected_direction=r.expected_direction,
                    limitations=r.limitations,
                    disclaimer=r.disclaimer,
                    user_status=feedback_map.get(r.recommendation_id, "active"),  # type: ignore[arg-type]
                )
            )

        if rec_report.insufficient_data:
            limitations = (
                f"Insufficient recent coverage ({obs_count} observation(s) in the {monitoring_days}-day window; "
                f"minimum {min_monitoring_days} required) to trigger full behavioural rule evaluations."
            )
        elif not items:
            limitations = (
                f"Evaluated {len(rules_evaluated)} rule checks across {obs_count} observation(s) in the "
                f"{monitoring_days}-day window; no threshold or longitudinal drift rules were triggered."
            )
        else:
            limitations = (
                f"Recommendations are rule-based exploratory suggestions grounded strictly in {obs_count} observation(s) "
                f"({avail_start.isoformat()} to {avail_end.isoformat()}) and are not guaranteed outcomes or clinical advice."
            )

        return TelemetryRecommendationsResponse(
            user_id=user_id,
            has_data=True,
            insufficient_data=bool(rec_report.insufficient_data),
            data_source=data_provenance,
            user_reported_count=user_cnt,
            synthetic_demo_count=synth_cnt,
            training_data_source=TrainingDataProvenance.NOT_APPLICABLE.value,
            personalization_scope=PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
            evaluation_date=avail_end,
            available_date_range=avail_range,
            monitoring_window=mon_window,
            monitoring_window_days=monitoring_days,
            min_monitoring_days=min_monitoring_days,
            observations_in_window=obs_count,
            total_available_records=total_records,
            completeness_ratio=completeness,
            rules_evaluated=rules_evaluated,
            rules_triggered=rules_triggered,
            recommendations=items,
            methodology=methodology_desc,
            disclaimer=build_recommendation_disclaimer(data_provenance),
            limitations=limitations,
        )

    @classmethod
    def get_simulation_baseline(
        cls,
        db: Session,
        user_id: str,
        source_filter: TelemetrySourceFilter = "all",
    ) -> TelemetrySimulationBaselineResponse:
        """Load persisted baseline inputs and baseline model predictions strictly for user_id."""
        from app.agent.tools import (
            ToolExecutionContext,
            _extract_user_forecasting_sequence,
            _get_context_training_provenance,
        )

        feature_bounds = {
            k: {bk: float(bv) for bk, bv in v.items()}
            for k, v in COLUMN_RANGES.items()
            if k in {
                "focus_duration_hours",
                "work_session_duration_hours",
                "sleep_hours",
                "screen_time_hours",
                "interruption_count",
                "tasks_planned",
                "tasks_completed",
                "inactivity_duration_hours",
            }
        }

        data_provenance, user_cnt, synth_cnt = cls._get_scoped_provenance(db, user_id, source_filter)
        df_eng = cls.get_user_telemetry_dataframe(
            db,
            user_id,
            include_engineered=True,
            source_filter=source_filter,
        )
        total_records = int(len(df_eng))

        if total_records == 0:
            return TelemetrySimulationBaselineResponse(
                user_id=user_id,
                has_data=False,
                data_source=DataProvenance.UNKNOWN.value,
                user_reported_count=user_cnt,
                synthetic_demo_count=synth_cnt,
                training_data_source=TrainingDataProvenance.NOT_APPLICABLE.value,
                personalization_scope=PersonalizationScope.UNKNOWN.value,
                origin_date=None,
                total_available_records=0,
                baseline_inputs=None,
                retrospective_baseline_prediction=None,
                forecasting_baseline_prediction=None,
                forecasting_eligible=False,
                forecasting_reason=(
                    "No persisted behavioural telemetry records exist for this account yet."
                ),
                feature_bounds=feature_bounds,
                limitations=(
                    "At least 1 persisted observation is needed for retrospective baseline simulation "
                    "and 7 consecutive daily observations for prospective LSTM forecasting."
                ),
            )

        parsed_dates = pd.to_datetime(df_eng["record_date"], errors="coerce").dt.date
        df_eng = df_eng.assign(_parsed_date=parsed_dates).dropna(subset=["_parsed_date"])
        df_eng = df_eng.sort_values("_parsed_date").reset_index(drop=True)
        latest_row = df_eng.iloc[-1]
        origin_dt: date = latest_row["_parsed_date"]

        baseline_inputs = TelemetrySimulationBaselineInputs(
            record_date=origin_dt,
            focus_duration_hours=cls._finite_float(latest_row.get("focus_duration_hours"), 2) or 0.0,
            work_session_duration_hours=cls._finite_float(latest_row.get("work_session_duration_hours"), 2) or 0.0,
            sleep_hours=cls._finite_float(latest_row.get("sleep_hours"), 2) or 0.0,
            screen_time_hours=cls._finite_float(latest_row.get("screen_time_hours"), 2) or 0.0,
            interruption_count=cls._finite_int(latest_row.get("interruption_count")) or 0,
            tasks_planned=cls._finite_int(latest_row.get("tasks_planned")) or 0,
            tasks_completed=cls._finite_int(latest_row.get("tasks_completed")) or 0,
            inactivity_duration_hours=cls._finite_float(latest_row.get("inactivity_duration_hours"), 2) or 0.0,
            observed_productivity_score=cls._finite_float(latest_row.get("productivity_score"), 2) or 0.0,
            work_session_utilization=cls._finite_float(latest_row.get("work_session_utilization"), 4),
            task_completion_rate=cls._finite_float(latest_row.get("task_completion_rate"), 4),
            inactivity_ratio=cls._finite_float(latest_row.get("inactivity_ratio"), 4),
        )

        ctx = ToolExecutionContext.get_instance()
        training_source = _get_context_training_provenance(ctx)

        retro_prep = ctx.retro_prep.transform(df_eng.iloc[-1:].copy())
        retro_pred = float(np.clip(float(ctx.retro_model.predict(retro_prep.X)[0]), 0.0, 100.0))

        baseline_seq, _, seq_err = _extract_user_forecasting_sequence(
            df_eng,
            feature_names=ctx.seq_features,
            lookback=ctx.lookback,
        )
        forecast_pred: Optional[float] = None
        if seq_err is None and baseline_seq is not None:
            no_op_fc = SimulationScenario(
                scenario_id="SIM-BASE-FC",
                name="Baseline Forecasting Anchor",
                task_type=SimulationTaskType.FUTURE_FORECASTING,
                modifications={"focus_duration_hours": 0.0},
                is_relative=True,
            )
            fc_res = ctx.simulator.simulate_forecasting(
                baseline_sequence=baseline_seq,
                scenario=no_op_fc,
                feature_names=ctx.seq_features,
                origin_date=origin_dt.isoformat(),
            )
            forecast_pred = cls._finite_float(float(np.clip(fc_res.baseline_prediction, 0.0, 100.0)), 2)

        return TelemetrySimulationBaselineResponse(
            user_id=user_id,
            has_data=True,
            data_source=data_provenance,
            user_reported_count=user_cnt,
            synthetic_demo_count=synth_cnt,
            training_data_source=training_source,
            personalization_scope=PersonalizationScope.USER_OBSERVATIONS_AND_GLOBAL_MODEL.value,
            origin_date=origin_dt,
            total_available_records=total_records,
            baseline_inputs=baseline_inputs,
            retrospective_baseline_prediction=cls._finite_float(retro_pred, 2),
            forecasting_baseline_prediction=forecast_pred,
            forecasting_eligible=seq_err is None,
            forecasting_reason=seq_err,
            feature_bounds=feature_bounds,
            limitations=(
                f"Baseline is anchored to your latest persisted observation ({origin_dt.isoformat()}) and evaluated "
                f"using global pre-trained models (training_data_source='{training_source}'). "
                "Hypothetical simulations never alter or persist telemetry."
            ),
        )

    @classmethod
    def run_what_if_simulation(
        cls,
        db: Session,
        user_id: str,
        payload: TelemetrySimulationRequest,
        source_filter: TelemetrySourceFilter = "all",
    ) -> TelemetrySimulationResponse:
        """Execute hypothetical scenario strictly from user_id telemetry without DB mutation."""
        from app.agent.tools import (
            ToolExecutionContext,
            _extract_user_forecasting_sequence,
            _get_context_training_provenance,
            _validate_simulation_modifications,
        )

        ctx = ToolExecutionContext.get_instance()
        training_source = _get_context_training_provenance(ctx)
        allowed_features = PREDICTOR_COLUMNS if payload.task_type == "retrospective" else ctx.seq_features
        clean_mods, mod_err = _validate_simulation_modifications(payload.modifications, allowed_features)
        if mod_err or clean_mods is None:
            raise ValueError(mod_err or "Invalid simulation modifications.")

        data_provenance, user_cnt, synth_cnt = cls._get_scoped_provenance(db, user_id, source_filter)
        df_eng = cls.get_user_telemetry_dataframe(
            db,
            user_id,
            include_engineered=True,
            source_filter=source_filter,
        )
        if df_eng.empty:
            return TelemetrySimulationResponse(
                user_id=user_id,
                has_data=False,
                insufficient_data=True,
                error_code="INSUFFICIENT_DATA",
                error="No persisted behavioural telemetry records exist for this account yet.",
                data_source=DataProvenance.UNKNOWN.value,
                user_reported_count=user_cnt,
                synthetic_demo_count=synth_cnt,
                training_data_source=TrainingDataProvenance.NOT_APPLICABLE.value,
                personalization_scope=PersonalizationScope.UNKNOWN.value,
                task_type=payload.task_type,
                parameter_mode=payload.parameter_mode,
                origin_date=None,
                persisted=False,
                non_causal_disclaimer=(
                    "No persisted observations available to anchor a hypothetical counterfactual calculation."
                ),
                limitations="Ingest persisted daily behavioural observations before running simulations.",
            )

        parsed_dates = pd.to_datetime(df_eng["record_date"], errors="coerce").dt.date
        df_eng = df_eng.assign(_parsed_date=parsed_dates).dropna(subset=["_parsed_date"])
        df_eng = df_eng.sort_values("_parsed_date").reset_index(drop=True)
        origin_dt: date = df_eng["_parsed_date"].iloc[-1]
        is_relative = payload.parameter_mode == "relative"

        if payload.task_type == "retrospective":
            latest_row = df_eng.iloc[-1].to_dict()
            scenario = SimulationScenario(
                scenario_id="API-SIM-RETRO",
                name="Authenticated Retrospective Counterfactual",
                task_type=SimulationTaskType.RETROSPECTIVE_ESTIMATION,
                modifications=clean_mods,
                is_relative=is_relative,
                description="User-requested hypothetical retrospective parameter adjustment.",
            )
            sim_res = ctx.simulator.simulate_retrospective(latest_row, scenario)
        else:
            baseline_seq, _, seq_err = _extract_user_forecasting_sequence(
                df_eng,
                feature_names=ctx.seq_features,
                lookback=ctx.lookback,
            )
            if seq_err or baseline_seq is None:
                return TelemetrySimulationResponse(
                    user_id=user_id,
                    has_data=True,
                    insufficient_data=True,
                    error_code="INSUFFICIENT_DATA",
                    error=seq_err or "Insufficient continuous historical observations for forecasting.",
                    data_source=data_provenance,
                    user_reported_count=user_cnt,
                    synthetic_demo_count=synth_cnt,
                    training_data_source=TrainingDataProvenance.NOT_APPLICABLE.value,
                    personalization_scope=PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
                    task_type="future_forecasting",
                    parameter_mode=payload.parameter_mode,
                    origin_date=origin_dt,
                    persisted=False,
                    non_causal_disclaimer=(
                        "Insufficient consecutive observations for LSTM prospective forecasting inference."
                    ),
                    limitations=seq_err or "Forecasting requires 7 consecutive daily observations without gaps.",
                )

            scenario = SimulationScenario(
                scenario_id="API-SIM-FC",
                name="Authenticated Forecasting Counterfactual",
                task_type=SimulationTaskType.FUTURE_FORECASTING,
                modifications=clean_mods,
                is_relative=is_relative,
                description="User-requested hypothetical next-day forecasting parameter adjustment.",
            )
            sim_res = ctx.simulator.simulate_forecasting(
                baseline_sequence=baseline_seq,
                scenario=scenario,
                feature_names=ctx.seq_features,
                origin_date=origin_dt.isoformat(),
            )

        coupled_names = ["work_session_utilization", "task_completion_rate", "inactivity_ratio"]
        recalculated = [
            f
            for f in coupled_names
            if f in sim_res.simulated_input and f not in sim_res.features_modified
        ]

        applied_changes: List[TelemetrySimulationChangeItem] = []
        seen: set[str] = set()
        for feat_name in list(sim_res.features_modified) + recalculated:
            if feat_name in seen:
                continue
            seen.add(feat_name)
            b_val = cls._finite_float(sim_res.baseline_input.get(feat_name), 4)
            s_val = cls._finite_float(sim_res.simulated_input.get(feat_name), 4)
            delta_val = (
                cls._finite_float(s_val - b_val, 4)
                if b_val is not None and s_val is not None
                else None
            )
            applied_changes.append(
                TelemetrySimulationChangeItem(
                    feature=feat_name,
                    baseline_value=b_val,
                    simulated_value=s_val,
                    delta=delta_val,
                    recalculated=feat_name in recalculated,
                )
            )

        return TelemetrySimulationResponse(
            user_id=user_id,
            has_data=True,
            insufficient_data=False,
            data_source=data_provenance,
            user_reported_count=user_cnt,
            synthetic_demo_count=synth_cnt,
            training_data_source=training_source,
            personalization_scope=PersonalizationScope.USER_OBSERVATIONS_AND_GLOBAL_MODEL.value,
            task_type=str(getattr(sim_res.task_type, "value", sim_res.task_type)),
            parameter_mode=payload.parameter_mode,
            origin_date=origin_dt,
            baseline_prediction=cls._finite_float(sim_res.baseline_prediction, 2),
            simulated_prediction=cls._finite_float(sim_res.simulated_prediction, 2),
            prediction_delta=cls._finite_float(sim_res.prediction_delta, 2),
            features_modified=list(sim_res.features_modified),
            recalculated_features=recalculated,
            applied_changes=applied_changes,
            baseline_input=dict(sim_res.baseline_input),
            simulated_input=dict(sim_res.simulated_input),
            is_out_of_distribution=bool(sim_res.is_out_of_distribution),
            warnings=list(sim_res.warnings),
            persisted=False,
            non_causal_disclaimer=sim_res.non_causal_disclaimer,
            limitations=(
                f"Hypothetical simulation evaluated over {origin_dt.isoformat()} user telemetry using global "
                f"pre-trained models (training_data_source='{training_source}'). "
                "Does not prove causality and does not persist changes to your telemetry records."
            ),
        )

    # ------------------------------------------------------------------
    # Human-Friendly Daily Check-in, Sample Data Governance & Patterns
    # ------------------------------------------------------------------

    _MOOD_LABEL_TO_SCORE = {
        "energized": 5,
        "focused": 5,
        "great": 5,
        "calm": 4,
        "good": 4,
        "steady": 4,
        "neutral": 3,
        "okay": 3,
        "tired": 2,
        "low": 2,
        "distracted": 2,
        "stressed": 1,
        "overwhelmed": 1,
    }

    @classmethod
    def _build_checkin_derived_metrics(cls, payload: DailyCheckinInput) -> dict[str, Any]:
        """Translate everyday daily check-in responses into consistent telemetry columns."""
        rec_date = payload.record_date or datetime.now(timezone.utc).date()
        observed_at = datetime(
            rec_date.year, rec_date.month, rec_date.day, 18, 0, 0, tzinfo=timezone.utc
        )
        breaks_count = int(payload.breaks_count) if payload.breaks_count is not None else None
        effective_breaks = breaks_count if breaks_count is not None else 0
        focus_hours = round(float(payload.focus_hours), 2)
        inactivity_raw = round(min(4.0, max(0.0, effective_breaks * 0.25)), 2)
        work_session = round(
            min(
                16.0,
                max(
                    focus_hours,
                    focus_hours + inactivity_raw,
                    0.5 if focus_hours == 0.0 and payload.tasks_planned > 0 else focus_hours,
                ),
            ),
            2,
        )
        inactivity_hours = min(inactivity_raw, work_session)
        interruption_count = min(
            200,
            max(0, effective_breaks + (3 if payload.distractions else 1)),
        )
        clean_mood_label = payload.mood_label.strip() if payload.mood_label else None
        mood_score: Optional[int] = None
        if clean_mood_label:
            mood_key = clean_mood_label.lower()
            fallback_mood = (
                max(1, min(5, int(round(payload.energy_level / 2.0))))
                if payload.energy_level is not None
                else 3
            )
            mood_score = cls._MOOD_LABEL_TO_SCORE.get(mood_key, fallback_mood)
        perceived_stress = (
            max(1, min(5, (int(payload.stress_level) + 1) // 2))
            if payload.stress_level is not None
            else None
        )
        completion_ratio = (
            float(payload.tasks_completed) / float(payload.tasks_planned)
            if payload.tasks_planned > 0
            else 0.0
        )
        focus_ratio = min(1.0, focus_hours / 6.0)
        weighted_sum = 0.45 * completion_ratio + 0.30 * focus_ratio
        total_weight = 0.75
        if payload.energy_level is not None:
            weighted_sum += 0.15 * (float(payload.energy_level) / 10.0)
            total_weight += 0.15
        if payload.stress_level is not None:
            weighted_sum += 0.10 * (float(11 - int(payload.stress_level)) / 10.0)
            total_weight += 0.10
        normalized_score = (weighted_sum / total_weight) if total_weight > 0 else 0.0
        productivity_score = round(
            max(5.0, min(100.0, 100.0 * normalized_score)),
            1,
        )
        return {
            "record_date": rec_date,
            "observed_at": observed_at,
            "sleep_hours": round(float(payload.sleep_hours), 2),
            "sleep_quality": int(payload.sleep_quality) if payload.sleep_quality is not None else None,
            "focus_duration_hours": focus_hours,
            "screen_time_hours": round(float(payload.screen_time_hours), 2),
            "tasks_planned": int(payload.tasks_planned),
            "tasks_completed": int(payload.tasks_completed),
            "task_difficulty_avg": round(float(payload.task_difficulty_avg or 3.0), 2),
            "work_session_duration_hours": work_session,
            "inactivity_duration_hours": inactivity_hours,
            "interruption_count": interruption_count,
            "mood_score": mood_score,
            "perceived_stress": perceived_stress,
            "productivity_score": productivity_score,
            "energy_level": int(payload.energy_level) if payload.energy_level is not None else None,
            "stress_level_10": int(payload.stress_level) if payload.stress_level is not None else None,
            "mood_label": clean_mood_label,
            "breaks_count": breaks_count,
            "distractions": payload.distractions,
            "notes": payload.notes,
        }

    @classmethod
    def get_checkin_status_for_date(
        cls,
        db: Session,
        user_id: str,
        target_date: Optional[date] = None,
    ) -> DailyCheckinStatusResponse:
        """Return whether the caller has checked in for target_date (default UTC today)."""
        check_date = target_date or datetime.now(timezone.utc).date()
        record = db.execute(
            select(BehavioralTelemetryRecord).where(
                BehavioralTelemetryRecord.user_id == user_id,
                BehavioralTelemetryRecord.record_date == check_date,
            )
        ).scalar_one_or_none()
        user_cnt, synth_cnt = cls.get_user_source_counts(db, user_id)
        return DailyCheckinStatusResponse(
            date=check_date,
            checked_in=record is not None,
            entry=cls.to_response(record) if record is not None else None,
            user_reported_count=user_cnt,
            synthetic_demo_count=synth_cnt,
            has_sample_data=synth_cnt > 0,
        )

    @classmethod
    def create_daily_checkin(
        cls,
        db: Session,
        user_id: str,
        payload: DailyCheckinInput,
    ) -> TelemetryRecordResponse:
        """Persist one user-reported daily check-in, rejecting duplicate entries per calendar date."""
        cls.verify_active_registered_user(db, user_id)
        mapped = cls._build_checkin_derived_metrics(payload)
        rec_date: date = mapped["record_date"]

        existing = db.execute(
            select(BehavioralTelemetryRecord).where(
                BehavioralTelemetryRecord.user_id == user_id,
                BehavioralTelemetryRecord.record_date == rec_date,
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise TelemetryConflictError(
                f"You already checked in for {rec_date.isoformat()}. Edit that day's check-in instead."
            )

        now = datetime.now(timezone.utc)
        row = BehavioralTelemetryRecord(
            id=f"tel_{uuid.uuid4().hex[:16]}",
            user_id=user_id,
            event_id=f"checkin_{user_id}_{rec_date.isoformat()}",
            data_source="user_reported",
            created_at=now,
            updated_at=now,
            **mapped,
        )
        db.add(row)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise TelemetryConflictError(
                f"A check-in already exists for {rec_date.isoformat()}."
            ) from exc
        db.refresh(row)
        return cls.to_response(row)

    @classmethod
    def update_daily_checkin(
        cls,
        db: Session,
        user_id: str,
        rec_date: date,
        payload: DailyCheckinInput,
    ) -> TelemetryRecordResponse:
        """Update an existing day's check-in strictly scoped to the authenticated owner."""
        cls.verify_active_registered_user(db, user_id)
        row = db.execute(
            select(BehavioralTelemetryRecord).where(
                BehavioralTelemetryRecord.user_id == user_id,
                BehavioralTelemetryRecord.record_date == rec_date,
            )
        ).scalar_one_or_none()
        if row is None:
            raise LookupError(f"No check-in was found for {rec_date.isoformat()}.")

        payload_for_date = payload.model_copy(update={"record_date": rec_date})
        mapped = cls._build_checkin_derived_metrics(payload_for_date)
        for field_name, value in mapped.items():
            setattr(row, field_name, value)
        row.data_source = "user_reported"
        row.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(row)
        return cls.to_response(row)

    @classmethod
    def delete_sample_data(
        cls,
        db: Session,
        user_id: str,
    ) -> SampleDataDeleteResponse:
        """Remove only synthetic demo rows for user_id while preserving user-reported check-ins."""
        cls.verify_active_registered_user(db, user_id)
        result = db.execute(
            delete(BehavioralTelemetryRecord).where(
                BehavioralTelemetryRecord.user_id == user_id,
                BehavioralTelemetryRecord.data_source == "synthetic_demo",
            )
        )
        deleted_count = int(result.rowcount or 0)
        db.commit()
        remaining_user, _ = cls.get_user_source_counts(db, user_id)
        if deleted_count > 0:
            msg = (
                f"Removed {deleted_count} sample day(s). "
                f"Kept {remaining_user} personal check-in(s) untouched."
            )
        else:
            msg = "No sample data was present to remove. Your personal check-ins remain intact."
        return SampleDataDeleteResponse(
            deleted_count=deleted_count,
            remaining_user_reported_count=remaining_user,
            message=msg,
        )

    @classmethod
    def get_personal_patterns(
        cls,
        db: Session,
        user_id: str,
        source_filter: TelemetrySourceFilter = "all",
    ) -> PersonalPatternsResponse:
        """Derive plain-language personal habit insights from persisted records only."""
        data_provenance, user_cnt, synth_cnt = cls._get_scoped_provenance(db, user_id, source_filter)
        filters = [BehavioralTelemetryRecord.user_id == user_id]
        if source_filter in ("user_reported", "synthetic_demo"):
            filters.append(BehavioralTelemetryRecord.data_source == source_filter)
        rows = list(
            db.scalars(
                select(BehavioralTelemetryRecord)
                .where(*filters)
                .order_by(asc(BehavioralTelemetryRecord.record_date))
            ).all()
        )
        total = len(rows)
        non_causal_note = (
            "These observations summarize associations in your logged days. "
            "They highlight helpful routines to experiment with, not medical advice or guaranteed causes."
        )

        if total == 0:
            return PersonalPatternsResponse(
                user_id=user_id,
                has_data=False,
                has_sufficient_data=False,
                data_source=DataProvenance.UNKNOWN.value,
                user_reported_count=user_cnt,
                synthetic_demo_count=synth_cnt,
                records_analyzed=0,
                minimum_required=5,
                patterns=[],
                summary_message="Log your first daily check-in to start building your personal insights.",
                non_causal_note=non_causal_note,
            )

        if total < 5:
            remaining = 5 - total
            return PersonalPatternsResponse(
                user_id=user_id,
                has_data=True,
                has_sufficient_data=False,
                data_source=data_provenance,
                user_reported_count=user_cnt,
                synthetic_demo_count=synth_cnt,
                records_analyzed=total,
                minimum_required=5,
                patterns=[],
                summary_message=(
                    f"You have logged {total} day(s) so far. "
                    f"Add {remaining} more daily check-in(s) so recurring personal patterns can appear reliably."
                ),
                non_causal_note=non_causal_note,
            )

        patterns: List[PatternInsightItem] = []

        def _completion(r: BehavioralTelemetryRecord) -> float:
            return (100.0 * r.tasks_completed / r.tasks_planned) if r.tasks_planned > 0 else 0.0

        def _energy(r: BehavioralTelemetryRecord) -> float:
            if r.energy_level is not None:
                return float(r.energy_level)
            return float((r.mood_score or 3) * 2)

        def _stress(r: BehavioralTelemetryRecord) -> float:
            if r.stress_level_10 is not None:
                return float(r.stress_level_10)
            return float((r.perceived_stress or 3) * 2)

        # 1. Sleep vs next/same-day focus & completion
        well_rested = [r for r in rows if r.sleep_hours >= 7.0]
        short_sleep = [r for r in rows if r.sleep_hours < 7.0]
        if len(well_rested) >= 2 and len(short_sleep) >= 2:
            rested_focus = float(np.mean([r.focus_duration_hours for r in well_rested]))
            short_focus = float(np.mean([r.focus_duration_hours for r in short_sleep]))
            rested_done = float(np.mean([_completion(r) for r in well_rested]))
            short_done = float(np.mean([_completion(r) for r in short_sleep]))
            focus_diff = rested_focus - short_focus
            if focus_diff >= 0.35:
                summary = (
                    f"On days with 7+ hours of sleep, you averaged {rested_focus:.1f}h of deep focus "
                    f"compared with {short_focus:.1f}h on shorter nights."
                )
            else:
                summary = (
                    f"Your focus stayed steady at {rested_focus:.1f}h on 7+ hour nights "
                    f"vs {short_focus:.1f}h on shorter nights."
                )
            patterns.append(
                PatternInsightItem(
                    pattern_id="sleep_and_focus",
                    title="Sleep and deep focus go hand in hand",
                    category="sleep",
                    summary=summary,
                    detail=(
                        f"Task completion averaged {rested_done:.0f}% after 7+ hours of sleep "
                        f"compared with {short_done:.0f}% when sleep dipped below 7 hours."
                    ),
                    confidence_note=f"Observed across {len(well_rested)} rested days vs {len(short_sleep)} shorter-sleep days.",
                    sample_size=total,
                    metric_highlight=f"{focus_diff:+.1f}h focus on 7+h sleep" if abs(focus_diff) >= 0.1 else f"{rested_focus:.1f}h avg focus",
                )
            )

        # 2. Screen time vs calm/energy
        screen_vals = [r.screen_time_hours for r in rows]
        screen_cut = float(np.median(screen_vals))
        lighter_screen = [r for r in rows if r.screen_time_hours <= screen_cut]
        heavier_screen = [r for r in rows if r.screen_time_hours > screen_cut]
        if len(lighter_screen) >= 2 and len(heavier_screen) >= 2:
            light_energy = float(np.mean([_energy(r) for r in lighter_screen]))
            heavy_energy = float(np.mean([_energy(r) for r in heavier_screen]))
            light_stress = float(np.mean([_stress(r) for r in lighter_screen]))
            heavy_stress = float(np.mean([_stress(r) for r in heavier_screen]))
            patterns.append(
                PatternInsightItem(
                    pattern_id="screen_time_balance",
                    title="Lighter screen days feel calmer",
                    category="screen_time",
                    summary=(
                        f"When total screen time stayed at or below {screen_cut:.1f}h, "
                        f"energy averaged {light_energy:.1f}/10 vs {heavy_energy:.1f}/10 on heavier screen days."
                    ),
                    detail=(
                        f"Reported stress averaged {heavy_stress:.1f}/10 on heavier screen days "
                        f"compared with {light_stress:.1f}/10 on lighter screen days."
                    ),
                    confidence_note=f"Split around your personal median of {screen_cut:.1f}h daily screen time.",
                    sample_size=total,
                    metric_highlight=f"{light_energy - heavy_energy:+.1f} energy on lighter days",
                )
            )

        # 3. Day-of-week rhythm
        by_weekday: dict[int, List[BehavioralTelemetryRecord]] = {}
        for r in rows:
            by_weekday.setdefault(r.record_date.weekday(), []).append(r)
        eligible_days = [(wd, grp) for wd, grp in by_weekday.items() if len(grp) >= 1]
        if len(eligible_days) >= 3:
            day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
            ranked_days = sorted(
                eligible_days,
                key=lambda item: float(np.mean([r.focus_duration_hours for r in item[1]])),
                reverse=True,
            )
            best_wd, best_grp = ranked_days[0]
            low_wd, low_grp = ranked_days[-1]
            best_focus = float(np.mean([r.focus_duration_hours for r in best_grp]))
            low_focus = float(np.mean([r.focus_duration_hours for r in low_grp]))
            workdays = [r for r in rows if r.record_date.weekday() < 5]
            weekends = [r for r in rows if r.record_date.weekday() >= 5]
            detail = (
                f"{day_names[best_wd]}s averaged {best_focus:.1f}h of deep focus "
                f"vs {low_focus:.1f}h on {day_names[low_wd]}s."
            )
            if workdays and weekends:
                wd_sleep = float(np.mean([r.sleep_hours for r in workdays]))
                we_sleep = float(np.mean([r.sleep_hours for r in weekends]))
                detail += f" Sleep averaged {we_sleep:.1f}h on weekends vs {wd_sleep:.1f}h on weekdays."
            patterns.append(
                PatternInsightItem(
                    pattern_id="weekly_rhythm",
                    title=f"{day_names[best_wd]} tends to be your strongest focus day",
                    category="schedule",
                    summary=(
                        f"Across your logged weeks, {day_names[best_wd]} stands out with "
                        f"{best_focus:.1f}h of deep focus on average."
                    ),
                    detail=detail,
                    confidence_note=f"Compared across {len(eligible_days)} days of the week in your log.",
                    sample_size=total,
                    metric_highlight=f"{day_names[best_wd]} peak ({best_focus:.1f}h)",
                )
            )

        # 4. Breaks & completion / fatigue
        with_breaks = [r for r in rows if r.breaks_count is not None]
        if len(with_breaks) >= 4:
            paced = [r for r in with_breaks if (r.breaks_count or 0) >= 2]
            unpaced = [r for r in with_breaks if (r.breaks_count or 0) < 2]
            if len(paced) >= 2 and len(unpaced) >= 2:
                paced_done = float(np.mean([_completion(r) for r in paced]))
                unpaced_done = float(np.mean([_completion(r) for r in unpaced]))
                paced_stress = float(np.mean([_stress(r) for r in paced]))
                unpaced_stress = float(np.mean([_stress(r) for r in unpaced]))
                patterns.append(
                    PatternInsightItem(
                        pattern_id="breaks_and_stamina",
                        title="Regular breaks support steadier completion",
                        category="breaks",
                        summary=(
                            f"Days with 2 or more intentional breaks averaged {paced_done:.0f}% task completion "
                            f"vs {unpaced_done:.0f}% with fewer breaks."
                        ),
                        detail=(
                            f"End-of-day stress also leaned lower with breaks ({paced_stress:.1f}/10 vs {unpaced_stress:.1f}/10)."
                        ),
                        confidence_note=f"Observed across {len(paced)} paced days vs {len(unpaced)} low-break days.",
                        sample_size=len(with_breaks),
                        metric_highlight=f"{paced_done - unpaced_done:+.0f}% completion with breaks",
                    )
                )

        # 5. Recent half vs earlier half trajectory
        half = total // 2
        if half >= 3:
            earlier = rows[:half]
            recent = rows[-half:]
            early_comp = float(np.mean([_completion(r) for r in earlier]))
            recent_comp = float(np.mean([_completion(r) for r in recent]))
            early_focus = float(np.mean([r.focus_duration_hours for r in earlier]))
            recent_focus = float(np.mean([r.focus_duration_hours for r in recent]))
            comp_delta = recent_comp - early_comp
            direction = "up" if comp_delta >= 2.0 else ("slightly softer" if comp_delta <= -2.0 else "steady")
            patterns.append(
                PatternInsightItem(
                    pattern_id="recent_consistency",
                    title="How your recent days compare with earlier check-ins",
                    category="trend",
                    summary=(
                        f"Your recent {half} days are {direction}: task completion sits at {recent_comp:.0f}% "
                        f"(earlier {early_comp:.0f}%) and focus is {recent_focus:.1f}h (earlier {early_focus:.1f}h)."
                    ),
                    detail=(
                        f"Tracking these shifts over time helps you spot what routines feel sustainable without burnout."
                    ),
                    confidence_note=f"Compares your most recent {half} entries against your earlier {half} entries.",
                    sample_size=total,
                    metric_highlight=f"{comp_delta:+.0f}% task follow-through",
                )
            )

        summary_msg = (
            f"Found {len(patterns)} personal pattern(s) across {total} logged days."
            if patterns
            else f"Logged {total} days so far. Keep checking in to surface stronger day-to-day contrasts."
        )

        return PersonalPatternsResponse(
            user_id=user_id,
            has_data=True,
            has_sufficient_data=True,
            data_source=data_provenance,
            user_reported_count=user_cnt,
            synthetic_demo_count=synth_cnt,
            records_analyzed=total,
            minimum_required=5,
            patterns=patterns,
            summary_message=summary_msg,
            non_causal_note=non_causal_note,
        )

    @classmethod
    def set_recommendation_feedback(
        cls,
        db: Session,
        user_id: str,
        recommendation_id: str,
        status_value: Literal["active", "completed", "dismissed"],
    ) -> SuggestionFeedbackResponse:
        """Persist user completion or dismissal status for a recommendation scoped strictly to user_id."""
        cls.verify_active_registered_user(db, user_id)
        cleaned_id = recommendation_id.strip()
        if not cleaned_id:
            raise ValueError("recommendation_id cannot be empty.")

        now = datetime.now(timezone.utc)
        existing = db.execute(
            select(SuggestionFeedbackRecord).where(
                SuggestionFeedbackRecord.user_id == user_id,
                SuggestionFeedbackRecord.recommendation_id == cleaned_id,
            )
        ).scalar_one_or_none()
        if existing is not None:
            existing.status = status_value
            existing.updated_at = now
        else:
            db.add(
                SuggestionFeedbackRecord(
                    id=f"sfb_{uuid.uuid4().hex[:16]}",
                    user_id=user_id,
                    recommendation_id=cleaned_id,
                    status=status_value,
                    updated_at=now,
                )
            )
        db.commit()
        msg_map = {
            "completed": "Marked suggestion as completed.",
            "dismissed": "Suggestion tucked away for now.",
            "active": "Restored suggestion to active list.",
        }
        return SuggestionFeedbackResponse(
            recommendation_id=cleaned_id,
            status=status_value,
            message=msg_map[status_value],
        )

    @classmethod
    def _build_forecast_preview(cls, df_eng: pd.DataFrame) -> ForecastPreview:
        """Compute non-causal LSTM next-day productivity estimate when >= 7 consecutive days exist."""
        default_disclaimer = (
            "Next-day trajectory is a statistical model estimate based on patterns learned offline — "
            "it is not a recorded day or a guaranteed result."
        )
        if df_eng is None or df_eng.empty:
            return ForecastPreview(
                eligible=False,
                explanation="Log at least 7 consecutive days to unlock next-day trajectory estimates.",
                disclaimer=default_disclaimer,
            )

        from app.agent.tools import ToolExecutionContext, _extract_user_forecasting_sequence
        from app.ml.simulation import SimulationScenario, SimulationTaskType

        ctx = ToolExecutionContext.get_instance()
        seq, origin_dt, seq_err = _extract_user_forecasting_sequence(
            df_eng,
            feature_names=ctx.seq_features,
            lookback=ctx.lookback,
        )
        if seq_err or seq is None or not origin_dt:
            return ForecastPreview(
                eligible=False,
                explanation=(
                    f"Log at least {ctx.lookback} consecutive daily entries without gaps to see a next-day trajectory estimate."
                ),
                disclaimer=default_disclaimer,
            )

        no_op = SimulationScenario(
            scenario_id="USER-PROGRESS-FORECAST",
            name="Baseline Next-Day Trajectory",
            task_type=SimulationTaskType.FUTURE_FORECASTING,
            modifications={"focus_duration_hours": 0.0},
            is_relative=True,
        )
        sim_res = ctx.simulator.simulate_forecasting(
            baseline_sequence=seq,
            scenario=no_op,
            feature_names=ctx.seq_features,
            origin_date=origin_dt,
        )
        pred = cls._finite_float(float(np.clip(sim_res.baseline_prediction, 0.0, 100.0)), 1)
        recent_scores = [float(x) for x in df_eng["productivity_score"].tail(7).dropna().tolist()]
        recent_avg = cls._finite_float(float(np.mean(recent_scores)), 1) if recent_scores else None
        direction: Literal["higher", "lower", "steady"] = "steady"
        if pred is not None and recent_avg is not None:
            diff = pred - recent_avg
            if diff >= 2.5:
                direction = "higher"
            elif diff <= -2.5:
                direction = "lower"
        if pred is None:
            return ForecastPreview(
                eligible=False,
                explanation="Unable to compute next-day estimate from current values.",
                disclaimer=default_disclaimer,
            )
        comp_phrase = (
            "slightly above"
            if direction == "higher"
            else ("slightly below" if direction == "lower" else "close to")
        )
        return ForecastPreview(
            eligible=True,
            predicted_score=pred,
            recent_avg_score=recent_avg,
            direction=direction,
            explanation=(
                f"Based on your last {ctx.lookback} consecutive days ending {origin_dt}, our temporal model "
                f"estimates a next-day productivity index around {pred:.1f}/100 ({comp_phrase} your 7-day average"
                + (f" of {recent_avg:.1f}" if recent_avg is not None else "")
                + ")."
            ),
            disclaimer=default_disclaimer,
        )

    @classmethod
    def get_user_behavioural_analysis(
        cls,
        db: Session,
        user_id: str,
        days: int = 30,
        source_filter: TelemetrySourceFilter = "all",
    ) -> UserBehaviouralAnalysisResponse:
        """Build comprehensive plain-language Behavioural Insights for the authenticated user."""
        data_provenance, user_cnt, synth_cnt = cls._get_scoped_provenance(db, user_id, source_filter)
        filters = [BehavioralTelemetryRecord.user_id == user_id]
        if source_filter in ("user_reported", "synthetic_demo"):
            filters.append(BehavioralTelemetryRecord.data_source == source_filter)

        all_rows = list(
            db.scalars(
                select(BehavioralTelemetryRecord)
                .where(*filters)
                .order_by(asc(BehavioralTelemetryRecord.record_date))
            ).all()
        )
        non_clinical_note = (
            "All insights summarize correlations observed strictly across your logged history. "
            "Correlations highlight habits worth exploring cleanly — they do not establish causation "
            "or constitute medical or clinical advice."
        )

        if not all_rows:
            return UserBehaviouralAnalysisResponse(
                user_id=user_id,
                has_data=False,
                has_sufficient_data=False,
                data_source=DataProvenance.UNKNOWN.value,
                user_reported_count=user_cnt,
                synthetic_demo_count=synth_cnt,
                records_analyzed=0,
                minimum_required=5,
                evidence_period_label=None,
                summary_headline="Log your daily check-ins to unlock personal behavioural analysis.",
                non_clinical_note=non_clinical_note,
                forecast_preview=ForecastPreview(
                    eligible=False,
                    explanation="Log at least 7 consecutive days to unlock next-day estimates.",
                    disclaimer=(
                        "Model forecasts are statistical estimates only, never recorded outcomes."
                    ),
                ),
            )

        rows = all_rows[-days:] if len(all_rows) > days else all_rows
        total = len(rows)
        start_d = rows[0].record_date
        end_d = rows[-1].record_date
        period_label = f"{start_d.isoformat()} to {end_d.isoformat()} ({total} days)"

        def _completion(r: BehavioralTelemetryRecord) -> float:
            return (100.0 * r.tasks_completed / r.tasks_planned) if r.tasks_planned > 0 else 0.0

        def _energy(r: BehavioralTelemetryRecord) -> float:
            return float(r.energy_level) if r.energy_level is not None else float((r.mood_score or 3) * 2)

        def _stress(r: BehavioralTelemetryRecord) -> float:
            return float(r.stress_level_10) if r.stress_level_10 is not None else float((r.perceived_stress or 3) * 2)

        series = [
            UserInsightPoint(
                record_date=r.record_date,
                focus_hours=round(float(r.focus_duration_hours), 2),
                sleep_hours=round(float(r.sleep_hours), 2),
                screen_time_hours=round(float(r.screen_time_hours), 2),
                productivity_score=round(float(r.productivity_score), 1),
                completion_pct=round(_completion(r), 1),
                energy_level=round(_energy(r), 1),
                stress_level=round(_stress(r), 1),
                breaks_count=r.breaks_count,
                data_source=getattr(r, "data_source", None) or "user_reported",
            )
            for r in rows
        ]

        df_eng = cls.get_user_telemetry_dataframe(
            db, user_id, include_engineered=True, source_filter=source_filter
        )
        forecast_preview = cls._build_forecast_preview(df_eng)

        if total < 5:
            remaining = 5 - total
            return UserBehaviouralAnalysisResponse(
                user_id=user_id,
                has_data=True,
                has_sufficient_data=False,
                data_source=data_provenance,
                user_reported_count=user_cnt,
                synthetic_demo_count=synth_cnt,
                records_analyzed=total,
                minimum_required=5,
                evidence_period_label=period_label,
                summary_headline=(
                    f"You have logged {total} day(s) so far. Check in for {remaining} more day(s) "
                    "to unlock full Focus, Sleep, Screen-Time, and Behavioural Change insights."
                ),
                non_clinical_note=non_clinical_note,
                series=series,
                forecast_preview=forecast_preview,
            )

        # 1. Focus Analysis
        focus_vals = [float(r.focus_duration_hours) for r in rows]
        focus_mean = float(np.mean(focus_vals))
        focus_std = float(np.std(focus_vals, ddof=1)) if total > 1 else 0.0
        focus_median = float(np.median(focus_vals))
        high_focus_days = sum(1 for v in focus_vals if v >= max(focus_median + 0.4, 4.8))
        low_focus_days = sum(1 for v in focus_vals if v <= min(focus_median - 0.4, 3.2))
        consistency_label = (
            "Steady" if focus_std <= 0.7 else ("Moderately varied" if focus_std <= 1.2 else "Wide daily swings")
        )
        half = total // 2
        early_focus = float(np.mean(focus_vals[:half]))
        recent_focus = float(np.mean(focus_vals[-half:]))
        focus_delta = recent_focus - early_focus
        focus_shift_text = (
            f"up {focus_delta:+.1f}h/day"
            if focus_delta >= 0.25
            else (f"down {focus_delta:.1f}h/day" if focus_delta <= -0.25 else "holding steady")
        )
        focus_block = BehaviouralNarrativeBlock(
            title="Deep Focus Rhythm",
            observation=(
                f"Daily focused work averaged {focus_mean:.1f}h across {total} days ({high_focus_days} strong focus days, "
                f"{low_focus_days} lighter focus days), with recent days {focus_shift_text} vs. earlier check-ins."
            ),
            why_it_matters=(
                "Consistent deep work blocks reduce mental switching costs and usually help wrap planned tasks without evening rush."
            ),
            evidence_period=period_label,
            action_suggestion=(
                "Protect one recurring 90-minute focus window at your sharpest hour and preview an extra focus hour in What If?"
            ),
            what_if_params={"focus_duration_hours": round(min(10.0, focus_mean + 0.75), 1)},
            ask_prompt="Why has my deep focus varied across recent days and what helps keep it steady?",
            metric_badge=f"{focus_mean:.1f}h avg · {consistency_label}",
        )

        # 2. Sleep and Productivity
        sleep_vals = [float(r.sleep_hours) for r in rows]
        prod_vals = [float(r.productivity_score) for r in rows]
        sleep_buckets: List[SleepGroupSummary] = []
        for b_label, predicate in [
            ("Under 6.5h", lambda s: s < 6.5),
            ("6.5h – 7.5h", lambda s: 6.5 <= s <= 7.5),
            ("Over 7.5h", lambda s: s > 7.5),
        ]:
            grp = [r for r in rows if predicate(float(r.sleep_hours))]
            if grp:
                sleep_buckets.append(
                    SleepGroupSummary(
                        label=b_label,
                        days_count=len(grp),
                        avg_focus_hours=round(float(np.mean([r.focus_duration_hours for r in grp])), 2),
                        avg_productivity_score=round(float(np.mean([r.productivity_score for r in grp])), 1),
                        avg_completion_pct=round(float(np.mean([_completion(r) for r in grp])), 1),
                    )
                )
        rested = [r for r in rows if float(r.sleep_hours) >= 7.0]
        short_sleep = [r for r in rows if float(r.sleep_hours) < 7.0]
        if len(rested) >= 2 and len(short_sleep) >= 2:
            r_prod = float(np.mean([r.productivity_score for r in rested]))
            s_prod = float(np.mean([r.productivity_score for r in short_sleep]))
            r_foc = float(np.mean([r.focus_duration_hours for r in rested]))
            s_foc = float(np.mean([r.focus_duration_hours for r in short_sleep]))
            sleep_obs = (
                f"On days with 7+ hours of sleep ({len(rested)} days), productivity averaged {r_prod:.1f}/100 and focus "
                f"averaged {r_foc:.1f}h, compared with {s_prod:.1f}/100 and {s_foc:.1f}h on shorter nights ({len(short_sleep)} days)."
            )
        else:
            sleep_obs = (
                f"Sleep averaged {float(np.mean(sleep_vals)):.1f}h across {total} logged days "
                f"alongside an average productivity score of {float(np.mean(prod_vals)):.1f}/100."
            )
        sleep_block = BehaviouralNarrativeBlock(
            title="Sleep & Next-Day Output",
            observation=sleep_obs,
            why_it_matters=(
                "Observational links show rest and sustained attention move together — though other factors like workload and breaks also contribute (correlation does not prove causation)."
            ),
            evidence_period=period_label,
            action_suggestion=(
                "Aim for consistent sleep closer to 7.5h and test how an extra hour of sleep shifts your projected score."
            ),
            what_if_params={"sleep_hours": round(min(9.5, float(np.mean(sleep_vals)) + 0.8), 1)},
            ask_prompt="Is my sleep pattern associated with my focus and productivity?",
            metric_badge=f"{float(np.mean(sleep_vals)):.1f}h avg sleep",
        )

        # 3. Energy & Stress
        energy_vals = [_energy(r) for r in rows]
        stress_vals = [_stress(r) for r in rows]
        avg_e = float(np.mean(energy_vals))
        avg_s = float(np.mean(stress_vals))
        high_e = [r for r in rows if _energy(r) >= 7.0]
        low_e = [r for r in rows if _energy(r) < 7.0]
        if len(high_e) >= 2 and len(low_e) >= 2:
            he_prod = float(np.mean([r.productivity_score for r in high_e]))
            le_prod = float(np.mean([r.productivity_score for r in low_e]))
            energy_obs = (
                f"Higher-energy days (7+/10, {len(high_e)} days) averaged {he_prod:.1f}/100 productivity vs. "
                f"{le_prod:.1f}/100 on lower-energy days ({len(low_e)} days). Recent stress averaged {avg_s:.1f}/10."
            )
        else:
            energy_obs = (
                f"Energy averaged {avg_e:.1f}/10 and end-of-day stress averaged {avg_s:.1f}/10 over this period."
            )
        energy_block = BehaviouralNarrativeBlock(
            title="Energy & Stress Balance",
            observation=energy_obs,
            why_it_matters=(
                "Protecting steady energy prevents late-week dips where effort rises while focus drops."
            ),
            evidence_period=period_label,
            action_suggestion=(
                "Take short recovery breaks between sessions on higher-load days to prevent evening fatigue."
            ),
            ask_prompt="How have my energy and stress levels moved across recent weeks?",
            metric_badge=f"Energy {avg_e:.1f}/10 · Stress {avg_s:.1f}/10",
        )

        # 4. Screen Time & Distractions
        screen_vals = [float(r.screen_time_hours) for r in rows]
        scr_med = float(np.median(screen_vals))
        light_scr = [r for r in rows if float(r.screen_time_hours) <= scr_med]
        heavy_scr = [r for r in rows if float(r.screen_time_hours) > scr_med]
        if len(light_scr) >= 2 and len(heavy_scr) >= 2:
            ls_foc = float(np.mean([r.focus_duration_hours for r in light_scr]))
            hs_foc = float(np.mean([r.focus_duration_hours for r in heavy_scr]))
            ls_str = float(np.mean([_stress(r) for r in light_scr]))
            hs_str = float(np.mean([_stress(r) for r in heavy_scr]))
            screen_obs = (
                f"Days under your {scr_med:.1f}h screen-time median averaged {ls_foc:.1f}h focus and {ls_str:.1f}/10 stress, "
                f"while heavier screen days averaged {hs_foc:.1f}h focus and {hs_str:.1f}/10 stress."
            )
        else:
            screen_obs = f"Total screen time averaged {float(np.mean(screen_vals)):.1f}h per logged day."
        dist_counts: dict[str, int] = {}
        for r in rows:
            if r.distractions and r.distractions.strip():
                key = r.distractions.strip()
                dist_counts[key] = dist_counts.get(key, 0) + 1
        top_distractions = [
            DistractionSummaryItem(label=k, days_count=v)
            for k, v in sorted(dist_counts.items(), key=lambda x: (-x[1], x[0]))[:4]
        ]
        screen_block = BehaviouralNarrativeBlock(
            title="Screen Time & Distraction Footprint",
            observation=screen_obs,
            why_it_matters=(
                "Extra passive screen hours often fragment attention and nudge evening stress upward without adding completed work."
            ),
            evidence_period=period_label,
            action_suggestion=(
                "Trim 1 hour of non-essential screen time or silence chat notifications during your primary focus block."
            ),
            what_if_params={"screen_time_hours": round(max(2.0, float(np.mean(screen_vals)) - 1.2), 1)},
            ask_prompt="Are heavier screen days affecting my concentration or stress?",
            metric_badge=f"{float(np.mean(screen_vals)):.1f}h avg screen",
        )

        # 5. Behavioural Consistency
        comp_vals = [_completion(r) for r in rows]
        early_prod = float(np.mean(prod_vals[:half]))
        recent_prod = float(np.mean(prod_vals[-half:]))
        prod_std = float(np.std(prod_vals, ddof=1)) if total > 1 else 0.0
        consistency_block = BehaviouralNarrativeBlock(
            title="Day-to-Day Stability",
            observation=(
                f"Productivity score averaged {recent_prod:.1f}/100 across your recent {half} days vs. {early_prod:.1f}/100 earlier, "
                f"with day-to-day focus variation evaluated as {consistency_label.lower()} (±{focus_std:.1f}h)."
            ),
            why_it_matters=(
                "Predictable daily rhythms make energy easier to sustain across full weeks than sporadic marathon sprints."
            ),
            evidence_period=period_label,
            action_suggestion="Keep daily planned tasks realistic (5–6 core items) so completion stays steady.",
            metric_badge=f"±{prod_std:.1f} pts spread",
        )

        # 6. Personal Strengths & Areas to Improve (grounded strictly in observed rows)
        strengths: List[BehaviouralNarrativeBlock] = []
        improvements: List[BehaviouralNarrativeBlock] = []

        avg_comp = float(np.mean(comp_vals))
        if avg_comp >= 75.0:
            strengths.append(
                BehaviouralNarrativeBlock(
                    title="Strong Task Follow-Through",
                    observation=f"You completed {avg_comp:.0f}% of your planned daily tasks across {total} days.",
                    why_it_matters="Setting achievable daily scopes builds reliable momentum without carryover stress.",
                    evidence_period=period_label,
                    action_suggestion="Preserve your current task-scoping habit on busy weekdays.",
                )
            )
        else:
            improvements.append(
                BehaviouralNarrativeBlock(
                    title="Right-Sizing Daily Task Plans",
                    observation=f"Average completion sat at {avg_comp:.0f}% across {total} logged days.",
                    why_it_matters="Overloaded daily lists leave unfinished work lingering into evening rest.",
                    evidence_period=period_label,
                    action_suggestion="Trim 1–2 optional tasks from daily plans so priority items finish cleanly.",
                    ask_prompt="How can I make my daily task plan more realistic?",
                )
            )

        if float(np.mean(sleep_vals)) >= 7.2:
            strengths.append(
                BehaviouralNarrativeBlock(
                    title="Restorative Sleep Baseline",
                    observation=f"Your nightly sleep averaged {float(np.mean(sleep_vals)):.1f}h across {total} days.",
                    why_it_matters="Consistent sleep anchors alertness and steadier mood through afternoon sessions.",
                    evidence_period=period_label,
                    action_suggestion="Keep protecting your regular wind-down window.",
                )
            )
        else:
            improvements.append(
                BehaviouralNarrativeBlock(
                    title="Rebuilding Evening Rest",
                    observation=f"Sleep averaged {float(np.mean(sleep_vals)):.1f}h per night, slightly under 7.2h.",
                    why_it_matters="Even modest sleep deficits show up quickly as shorter deep-focus blocks.",
                    evidence_period=period_label,
                    action_suggestion="Aim to wind down 30 minutes earlier and test +1h sleep in What If?",
                    what_if_params={"sleep_hours": round(min(9.0, float(np.mean(sleep_vals)) + 1.0), 1)},
                    ask_prompt="What happens if I increase my sleep duration toward 7.5–8 hours?",
                )
            )

        with_breaks = [r for r in rows if r.breaks_count is not None]
        if with_breaks:
            avg_breaks = float(np.mean([float(r.breaks_count or 0) for r in with_breaks]))
            if avg_breaks >= 2.5:
                strengths.append(
                    BehaviouralNarrativeBlock(
                        title="Intentional Pacing & Breaks",
                        observation=f"You averaged {avg_breaks:.1f} intentional breaks per logged day.",
                        why_it_matters="Short reset pauses help prevent late-day mental fatigue.",
                        evidence_period=period_label,
                        action_suggestion="Continue taking brief screen-free pauses between focus blocks.",
                    )
                )
            elif avg_breaks < 2.0:
                improvements.append(
                    BehaviouralNarrativeBlock(
                        title="Adding Short Recovery Breaks",
                        observation=f"Average breaks sat at {avg_breaks:.1f}/day across logged entries.",
                        why_it_matters="Long unbroken sessions raise reported end-of-day tension.",
                        evidence_period=period_label,
                        action_suggestion="Schedule at least 2 short 10–15 minute breaks away from screens daily.",
                        ask_prompt="How do breaks help my daily energy and focus?",
                    )
                )

        if focus_delta >= 0.25 and not strengths:
            strengths.append(
                BehaviouralNarrativeBlock(
                    title="Upward Deep-Focus Trend",
                    observation=f"Recent focus hours climbed from {early_focus:.1f}h to {recent_focus:.1f}h/day.",
                    why_it_matters="More uninterrupted focus allows higher-value progress in fewer total desk hours.",
                    evidence_period=period_label,
                    action_suggestion="Keep safeguarding the morning conditions driving this improvement.",
                )
            )

        if float(np.mean(screen_vals)) > 7.5:
            improvements.append(
                BehaviouralNarrativeBlock(
                    title="Reducing Excess Screen Load",
                    observation=f"Screen time averaged {float(np.mean(screen_vals)):.1f}h/day over the period.",
                    why_it_matters="High daily screen totals often coincide with higher stress and extra interruptions.",
                    evidence_period=period_label,
                    action_suggestion="Try trimming screen hours by 1h/day and preview the effect in What If?",
                    what_if_params={"screen_time_hours": round(max(3.0, float(np.mean(screen_vals)) - 1.0), 1)},
                    ask_prompt="How could trimming screen time change my daily balance?",
                )
            )

        # 7. Behavioural Changes (internally using statistical drift detection, translated cleanly!)
        human_habit_labels = {
            "focus_duration_hours": ("Deep focus time", "hrs/day", "Protect your primary focus window on key workdays."),
            "sleep_hours": ("Sleep duration", "hrs/night", "Keep a steady evening shutdown routine."),
            "screen_time_hours": ("Daily screen time", "hrs/day", "Trim extra screen exposure outside core sessions."),
            "productivity_score": ("Productivity index", "pts", "Review sleep, breaks, and task scope together."),
            "task_completion_rate": ("Task completion", "%", "Scope 4–6 clear priority items each morning."),
            "interruption_count": ("Daily interruptions", "/day", "Batch non-urgent messages during scheduled check-ins."),
            "work_session_utilization": ("Focus efficiency", "%", "Group focused sprints together with clearer breaks."),
            "inactivity_ratio": ("Break & pause share", "%", "Keep intentional pauses balanced with work sprints."),
        }

        shifts: List[BehaviouralShiftItem] = []
        changes_summary = "Your recent habits look largely consistent with your earlier baseline."
        if len(all_rows) >= 11 and not df_eng.empty:
            parsed_d = pd.to_datetime(df_eng["record_date"], errors="coerce").dt.date
            df_clean = df_eng.assign(_pd=parsed_d).dropna(subset=["_pd"]).sort_values("_pd")
            eval_end = df_clean["_pd"].iloc[-1].isoformat()
            ref_days = min(14, max(7, len(df_clean) - 7))
            drift_rep = detect_user_drift(
                user_df=df_clean,
                evaluation_date=eval_end,
                config=DriftDetectionConfig(reference_window_days=ref_days, comparison_window_days=7),
            )
            for feat_key, res in drift_rep.feature_results.items():
                if feat_key not in human_habit_labels:
                    continue
                status_val = str(getattr(res.status, "value", res.status))
                dir_val = str(getattr(res.direction, "value", res.direction))
                if status_val in ("strong_drift", "tentative_drift") or getattr(res, "is_practically_meaningful", False):
                    h_name, unit, tip = human_habit_labels[feat_key]
                    e_mean = float(res.reference_summary.mean) if getattr(res, "reference_summary", None) and res.reference_summary.mean is not None else None
                    r_mean = float(res.comparison_summary.mean) if getattr(res, "comparison_summary", None) and res.comparison_summary.mean is not None else None
                    if e_mean is not None and r_mean is not None and unit == "%":
                        e_mean *= 100.0
                        r_mean *= 100.0
                    direction: Literal["higher", "lower", "shifted"] = (
                        "higher"
                        if dir_val == "increase"
                        else ("lower" if dir_val == "decrease" else "shifted")
                    )
                    shifts.append(
                        BehaviouralShiftItem(
                            habit_area=h_name,
                            direction=direction,
                            earlier_avg=round(e_mean, 1) if e_mean is not None else None,
                            recent_avg=round(r_mean, 1) if r_mean is not None else None,
                            unit=unit,
                            summary=(
                                f"Recent {h_name.lower()} moved {direction}"
                                + (
                                    f" ({e_mean:.1f} → {r_mean:.1f} {unit})"
                                    if e_mean is not None and r_mean is not None
                                    else ""
                                )
                                + " compared with your prior baseline."
                            ),
                            why_it_matters=f"Tracking noticeable shifts in {h_name.lower()} helps you spot what worked or what added friction recently.",
                            action_suggestion=tip,
                        )
                    )
            if shifts:
                changes_summary = (
                    f"Detected {len(shifts)} meaningful shift(s) in your recent week compared with earlier weeks."
                )

        summary_headline = (
            f"Across {total} days ({start_d.isoformat()} to {end_d.isoformat()}), your focus averaged "
            f"{focus_mean:.1f}h/day with {avg_comp:.0f}% task follow-through."
        )

        return UserBehaviouralAnalysisResponse(
            user_id=user_id,
            has_data=True,
            has_sufficient_data=True,
            data_source=data_provenance,
            user_reported_count=user_cnt,
            synthetic_demo_count=synth_cnt,
            records_analyzed=total,
            minimum_required=5,
            evidence_period_label=period_label,
            summary_headline=summary_headline,
            non_clinical_note=non_clinical_note,
            series=series,
            focus_analysis=focus_block,
            focus_high_days=high_focus_days,
            focus_low_days=low_focus_days,
            focus_consistency_label=consistency_label,
            sleep_and_productivity=sleep_block,
            sleep_groups=sleep_buckets,
            energy_and_stress=energy_block,
            avg_energy=round(avg_e, 1),
            avg_stress=round(avg_s, 1),
            screen_time_analysis=screen_block,
            top_distractions=top_distractions,
            behavioural_consistency=consistency_block,
            personal_strengths=strengths,
            areas_to_improve=improvements,
            behavioural_changes=shifts,
            changes_summary=changes_summary,
            forecast_preview=forecast_preview,
        )
