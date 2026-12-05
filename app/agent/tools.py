"""Registered ML and behavioural analytics tools for Milestone 8 agent."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import math
import re
import threading
import time
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple
import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
import torch

from app.agent.models import (
    DataProvenance,
    PersonalizationScope,
    TrainingDataProvenance,
    describe_input_provenance,
    normalize_data_provenance,
    normalize_training_provenance,
)
from app.core.config import get_settings
from app.data_pipeline.feature_engineering import engineer_features
from app.data_pipeline.schema import PREDICTOR_COLUMNS, RAW_COLUMNS
from app.data_pipeline.splitting import chronological_split
from app.db.models.user import User
from app.ml.drift import DriftDetectionConfig, DriftStatus, detect_user_drift
from app.ml.feature_aliases import (
    humanize_feature_name,
    normalize_simulation_feature_name,
)
from app.ml.recommendations import (
    build_recommendation_disclaimer,
    generate_recommendations as run_rec_engine,
)
from app.ml.simulation import (
    SimulationScenario,
    SimulationTaskType,
    WhatIfSimulator,
)
from app.ml.temporal import (
    ProductivityLSTM,
    TemporalPreprocessor,
    build_seeded_lstm,
    build_temporal_sequences,
    train_lstm_forecaster,
)
from app.services.preprocessing import BehavioralDataPreprocessor
from app.services.synthetic_data import generate_synthetic_data

_SYNTHETIC_EXACT_RE = re.compile(r"^synthetic_(\d{4})$")
_SYNTHETIC_DEMO_ALIAS_RE = re.compile(r"^synthetic_user_(\d{2})$")


@dataclass(frozen=True)
class _ToolExecutionScope:
    authorized_user: Optional[str] = None
    db: Optional[Any] = None
    allow_demo_mode: Optional[bool] = None


_EXECUTION_SCOPE: ContextVar[_ToolExecutionScope] = ContextVar(
    "tool_execution_scope",
    default=_ToolExecutionScope(),
)


@contextmanager
def tool_execution_scope(
    authorized_user: Optional[str] = None,
    db: Optional[Any] = None,
    allow_demo_mode: Optional[bool] = None,
) -> Iterator[None]:
    """Bind authenticated user identity, DB session, and demo policy for tool calls."""
    token = _EXECUTION_SCOPE.set(
        _ToolExecutionScope(
            authorized_user=authorized_user,
            db=db,
            allow_demo_mode=allow_demo_mode,
        )
    )
    try:
        yield
    finally:
        _EXECUTION_SCOPE.reset(token)


def is_synthetic_persona_id(user_id: Optional[str]) -> bool:
    """Return True strictly for explicit synthetic demo persona identifiers."""
    if not user_id or not isinstance(user_id, str):
        return False
    return bool(_SYNTHETIC_EXACT_RE.match(user_id) or _SYNTHETIC_DEMO_ALIAS_RE.match(user_id))


def _map_synthetic_demo_id(user_id: str) -> Optional[str]:
    """Map an explicit synthetic demo persona alias without arbitrary digit inference."""
    if _SYNTHETIC_EXACT_RE.match(user_id):
        return user_id
    alias_match = _SYNTHETIC_DEMO_ALIAS_RE.match(user_id)
    if alias_match:
        idx = int(alias_match.group(1))
        return f"synthetic_{idx + 1:04d}"
    return None


class ToolExecutionContext:
    """Lazy-loaded, cached context for synthetic data and fitted ML models."""

    _instance: Optional["ToolExecutionContext"] = None
    _instance_lock: threading.RLock = threading.RLock()

    def __init__(self, n_users: int = 50, n_days: int = 90, seed: int = 42):
        self.seed = seed
        self.n_users = n_users
        self.n_days = n_days

        # 1. Generate baseline dataset and engineer features
        self.df_raw = generate_synthetic_data(n_users=n_users, n_days=n_days, seed=seed, scenario="baseline")
        self.df_eng = engineer_features(self.df_raw, include_target_derived=False)

        # 2. Chronological splits
        train_raw, val_raw, test_raw, split_rep = chronological_split(self.df_eng, 0.70, 0.15, 0.15)
        self.split_rep = split_rep

        # 3. Fit Retrospective Model & Preprocessor
        self.retro_prep = BehavioralDataPreprocessor(target_col="productivity_score", clip_outliers=True)
        train_prep = self.retro_prep.fit_transform(train_raw)
        self.retro_model = LinearRegression()
        self.retro_model.fit(train_prep.X, train_prep.y)

        # Precompute IQR bounds
        self.iqr_bounds = {
            k: {"lower": v[0], "upper": v[1]}
            for k, v in self.retro_prep.outlier_bounds_.items()
        }

        # 4. Fit Prospective Temporal Forecaster & Preprocessor
        self.seq_features = [
            "sleep_hours", "sleep_quality", "focus_duration_hours", "screen_time_hours",
            "tasks_planned", "tasks_completed", "task_difficulty_avg",
            "work_session_duration_hours", "inactivity_duration_hours", "interruption_count",
            "mood_score", "perceived_stress", "task_completion_rate",
            "work_session_utilization", "inactivity_ratio", "day_of_week", "is_weekend",
            "rolling_focus_std_7d", "work_session_frequency_7d", "productivity_score",
        ]
        self.seqs = build_temporal_sequences(
            df=self.df_eng,
            feature_cols=self.seq_features,
            target_col="productivity_score",
            lookback=7,
            val_start_date=split_rep.validation.min_date,
            val_end_date=split_rep.validation.max_date,
            test_start_date=split_rep.test.min_date,
            test_end_date=split_rep.test.max_date,
        )
        self.temporal_prep = TemporalPreprocessor(scale_target=True)
        self.temporal_prep.fit(train_raw, feature_names=self.seq_features, target_col="productivity_score")

        lstm_arch = build_seeded_lstm(
            input_dim=len(self.seq_features),
            hidden_dim=32,
            num_layers=1,
            dropout=0.1,
            seed=seed,
        )
        self.forecasting_lstm, _, _ = train_lstm_forecaster(
            model=lstm_arch,
            train_data=self.seqs["train"],
            val_data=self.seqs["val"],
            preprocessor=self.temporal_prep,
            epochs=5,
            patience=3,
            seed=seed,
        )

        # 5. Build WhatIfSimulator
        self.simulator = WhatIfSimulator(
            retrospective_model=self.retro_model,
            retrospective_preprocessor=self.retro_prep,
            forecasting_model=self.forecasting_lstm,
            forecasting_preprocessor=self.temporal_prep,
            iqr_bounds=self.iqr_bounds,
        )
        self.lookback = 7
        self.training_data_source: str = TrainingDataProvenance.SYNTHETIC_COHORT.value
        self._telemetry_lock = threading.RLock()
        # Strictly partitioned telemetry registry for real registered users (usr_*, DB accounts)
        self._real_user_raw: Dict[str, pd.DataFrame] = {}
        self._real_user_eng: Dict[str, pd.DataFrame] = {}
        self._real_user_sources: Dict[str, str] = {}

    def register_user_telemetry(
        self,
        user_id: str,
        raw_df: pd.DataFrame,
        data_source: str = DataProvenance.REAL_USER_TELEMETRY.value,
    ) -> None:
        """Register validated real-user historical telemetry partitioned strictly by user_id."""
        if not user_id or is_synthetic_persona_id(user_id):
            raise ValueError(f"Invalid real user identifier for telemetry registration: '{user_id}'.")
        if raw_df is None or raw_df.empty:
            raise ValueError("Telemetry DataFrame cannot be empty.")
        if "user_id" not in raw_df.columns or "record_date" not in raw_df.columns:
            raise ValueError("Telemetry DataFrame must contain 'user_id' and 'record_date' columns.")
        observed_users = set(raw_df["user_id"].astype(str).unique())
        if observed_users != {user_id}:
            raise ValueError(
                f"Cross-user telemetry isolation violation: expected only '{user_id}', found {sorted(observed_users)}."
            )

        clean_raw = raw_df.copy()
        clean_raw["user_id"] = clean_raw["user_id"].astype(str)
        eng_df = engineer_features(clean_raw, include_target_derived=False)
        resolved_source = normalize_data_provenance(data_source)
        with self._telemetry_lock:
            self._real_user_raw[user_id] = clean_raw
            self._real_user_eng[user_id] = eng_df
            self._real_user_sources[user_id] = resolved_source

    def clear_user_telemetry(self, user_id: Optional[str] = None) -> None:
        """Clear registered real-user telemetry (for a single user or all users)."""
        with self._telemetry_lock:
            if user_id is None:
                self._real_user_raw.clear()
                self._real_user_eng.clear()
                self._real_user_sources.clear()
            else:
                self._real_user_raw.pop(user_id, None)
                self._real_user_eng.pop(user_id, None)
                self._real_user_sources.pop(user_id, None)

    def get_user_telemetry(self, user_id: str, dataset: str = "raw") -> Optional[pd.DataFrame]:
        """Return isolated telemetry DataFrame for a real user without synthetic fallback."""
        with self._telemetry_lock:
            store = self._real_user_eng if dataset == "eng" else self._real_user_raw
            df = store.get(user_id)
            if df is None or df.empty:
                return None
            scoped = df[df["user_id"] == user_id].copy()
        return scoped.sort_values("record_date") if not scoped.empty else None

    def get_user_data_source(self, user_id: str) -> str:
        """Return explicit provenance recorded for an in-memory user registration."""
        with self._telemetry_lock:
            return normalize_data_provenance(self._real_user_sources.get(user_id))

    @classmethod
    def get_instance(cls) -> "ToolExecutionContext":
        with cls._instance_lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    @classmethod
    def reset_instance(cls) -> None:
        with cls._instance_lock:
            cls._instance = None


def _get_context_training_provenance(ctx: Any) -> str:
    """Resolve model training provenance from context metadata without inventing defaults."""
    return normalize_training_provenance(getattr(ctx, "training_data_source", None))


def _resolve_user_telemetry(
    user_id: str,
    dataset: str = "raw",
) -> Tuple[Optional[pd.DataFrame], Optional[Dict[str, Any]], str]:
    """Resolve behavioral telemetry strictly enforcing user identity, DB status, and provenance."""
    unknown_src = DataProvenance.UNKNOWN.value
    if not user_id or not isinstance(user_id, str):
        return None, {
            "user_id": user_id,
            "record_count": 0,
            "data_source": unknown_src,
            "error_code": "INVALID_USER",
            "error": "Authenticated user_id is required.",
        }, unknown_src

    scope = _EXECUTION_SCOPE.get()
    if scope.authorized_user and user_id != scope.authorized_user:
        return None, {
            "user_id": user_id,
            "record_count": 0,
            "data_source": unknown_src,
            "error_code": "UNAUTHORIZED_CROSS_USER",
            "error": f"Unauthorized cross-user access: authenticated as '{scope.authorized_user}', cannot access '{user_id}'.",
        }, unknown_src

    is_synthetic = is_synthetic_persona_id(user_id)

    # Verify registered DB account existence and active status when DB session is active
    if scope.db is not None:
        db_user = scope.db.get(User, user_id)
        if not is_synthetic:
            if db_user is None:
                return None, {
                    "user_id": user_id,
                    "record_count": 0,
                    "data_source": unknown_src,
                    "error_code": "USER_NOT_FOUND",
                    "error": f"User account '{user_id}' was not found or has been deleted.",
                }, unknown_src
            if not db_user.is_active:
                return None, {
                    "user_id": user_id,
                    "record_count": 0,
                    "data_source": unknown_src,
                    "error_code": "USER_INACTIVE",
                    "error": f"User account '{user_id}' is inactive or deactivated.",
                }, unknown_src
        elif db_user is not None and not db_user.is_active:
            return None, {
                "user_id": user_id,
                "record_count": 0,
                "data_source": unknown_src,
                "error_code": "USER_INACTIVE",
                "error": f"User account '{user_id}' is inactive or deactivated.",
            }, unknown_src

    demo_enabled = (
        scope.allow_demo_mode
        if scope.allow_demo_mode is not None
        else get_settings().dev_tokens_enabled
    )

    ctx = ToolExecutionContext.get_instance()

    if is_synthetic:
        if not demo_enabled:
            return None, {
                "user_id": user_id,
                "record_count": 0,
                "data_source": unknown_src,
                "error_code": "DEMO_MODE_DISABLED",
                "error": (
                    f"Synthetic demo persona '{user_id}' is disabled outside explicitly enabled "
                    "development/demo environments."
                ),
            }, unknown_src
        mapped_id = _map_synthetic_demo_id(user_id)
        source_df = ctx.df_eng if dataset == "eng" else ctx.df_raw
        user_rows = source_df[source_df["user_id"] == mapped_id].sort_values("record_date")
        if user_rows.empty:
            return None, {
                "user_id": user_id,
                "record_count": 0,
                "data_source": unknown_src,
                "error_code": "TELEMETRY_NOT_FOUND",
                "error": f"No telemetry records found for user {user_id}.",
            }, unknown_src
        return user_rows.copy(), None, DataProvenance.SYNTHETIC_DEMO_TELEMETRY.value

    # Real user path: strictly database-authoritative whenever scope.db is active.
    # Never fall back to process-local in-memory telemetry or synthetic personas when a DB session exists.
    if scope.db is not None:
        from app.services.telemetry_service import TelemetryService

        db_rows = TelemetryService.get_user_telemetry_dataframe(
            scope.db,
            user_id,
            include_engineered=(dataset == "eng"),
        )
        if db_rows is None or db_rows.empty:
            return None, {
                "user_id": user_id,
                "record_count": 0,
                "records_analyzed": 0,
                "insufficient_data": True,
                "data_source": unknown_src,
                "error_code": "INSUFFICIENT_DATA",
                "error": (
                    f"Insufficient historical telemetry for user '{user_id}'. "
                    "No persisted behavioral telemetry records were found."
                ),
            }, unknown_src
        actual_source, _, _ = TelemetryService._get_scoped_provenance(
            scope.db,
            user_id,
            source_filter="all",
        )
        return db_rows, None, actual_source

    # Non-DB development/test path: permitted only when no database session is active.
    real_rows = ctx.get_user_telemetry(user_id, dataset=dataset)
    if real_rows is None or real_rows.empty:
        return None, {
            "user_id": user_id,
            "record_count": 0,
            "records_analyzed": 0,
            "insufficient_data": True,
            "data_source": unknown_src,
            "error_code": "INSUFFICIENT_DATA",
            "error": (
                f"Insufficient historical telemetry for user '{user_id}'. "
                "No real-user behavioral records were found."
            ),
        }, unknown_src

    return real_rows, None, ctx.get_user_data_source(user_id)


def _extract_user_forecasting_sequence(
    user_rows: pd.DataFrame,
    feature_names: Sequence[str],
    lookback: int = 7,
) -> Tuple[Optional[np.ndarray], Optional[str], Optional[str]]:
    """Build the latest contiguous lookback sequence belonging strictly to this user."""
    if user_rows is None or user_rows.empty:
        return None, None, "No historical telemetry records available for forecasting."

    if "user_id" in user_rows.columns and user_rows["user_id"].nunique() > 1:
        return None, None, "Cross-user telemetry violation: forecasting sequence requires single-user history."

    missing_cols = [c for c in feature_names if c not in user_rows.columns]
    if missing_cols:
        return None, None, f"Missing required forecasting telemetry features: {missing_cols}."

    sorted_df = user_rows.copy()
    sorted_df["_dt"] = pd.to_datetime(sorted_df["record_date"], errors="coerce")
    if sorted_df["_dt"].isna().any():
        return None, None, "Invalid record_date values present in user telemetry."
    sorted_df = sorted_df.sort_values("_dt").reset_index(drop=True)

    if len(sorted_df) < lookback:
        latest_date = str(sorted_df["record_date"].iloc[-1])
        return (
            None,
            latest_date,
            f"Insufficient historical telemetry for forecasting (latest record_date={latest_date}): "
            f"found {len(sorted_df)} day(s), requires {lookback} consecutive daily records.",
        )

    # Strictly anchor the forecasting window to the latest `lookback` observations;
    # never silently fall back to an older historical block when recent data has gaps.
    latest_slice = sorted_df.iloc[-lookback:]
    latest_date = str(latest_slice["record_date"].iloc[-1])
    normalized_dates = latest_slice["_dt"].dt.normalize().tolist()

    for i in range(1, len(normalized_dates)):
        day_diff = (normalized_dates[i] - normalized_dates[i - 1]).days
        if day_diff != 1:
            prev_str = str(latest_slice["record_date"].iloc[i - 1])
            curr_str = str(latest_slice["record_date"].iloc[i])
            return (
                None,
                latest_date,
                f"Insufficient continuous daily telemetry for forecasting ending at {latest_date}: "
                f"gap detected between {prev_str} and {curr_str} (day_diff={day_diff}, "
                f"requires {lookback} consecutive daily records without gaps).",
            )

    feat_matrix = latest_slice[list(feature_names)].astype(float).to_numpy()
    if np.isinf(feat_matrix).any():
        return None, latest_date, "Non-finite values detected in historical forecasting sequence."

    seq = np.expand_dims(feat_matrix.astype(np.float32), axis=0)
    return seq, latest_date, None


def _validate_simulation_modifications(
    modifications: Any,
    allowed_features: Sequence[str],
) -> Tuple[Optional[Dict[str, float]], Optional[str]]:
    """Normalize feature aliases, then validate modification names and numeric values."""
    if not isinstance(modifications, dict) or len(modifications) == 0:
        return None, "Scenario adjustments must include at least one behavioural factor and numeric change."

    allowed_set = set(allowed_features) - {"productivity_score"}
    cleaned: Dict[str, float] = {}
    for raw_name, raw_val in modifications.items():
        if not isinstance(raw_name, str) or not raw_name.strip():
            return None, "Each scenario adjustment factor must be a non-empty feature name."

        canon_name = normalize_simulation_feature_name(raw_name)
        if canon_name not in allowed_set:
            if canon_name == "energy_level":
                return (
                    None,
                    "Simulation cannot adjust Energy level directly. Supported adjustments include "
                    "Sleep duration, Sleep quality, Deep focus time, Screen time, Work session length, "
                    "Inactive time, Daily interruptions, Tasks planned/completed, Stress level, and Mood.",
                )
            return (
                None,
                f"Unsupported simulation factor '{raw_name}'. Supported factors include "
                "Sleep duration, Sleep quality, Deep focus time, Screen time, Work session length, "
                "Inactive time, Daily interruptions, Tasks planned/completed, Stress level, and Mood.",
            )
        if isinstance(raw_val, bool) or not isinstance(raw_val, (int, float)) or not math.isfinite(float(raw_val)):
            friendly = humanize_feature_name(canon_name)
            return (
                None,
                f"Invalid adjustment value for {friendly}: expected a finite number (received {raw_val!r}).",
            )
        cleaned[canon_name] = float(raw_val)

    return cleaned, None


def _safe_mean(df: pd.DataFrame, col: str, decimals: int = 2) -> Optional[float]:
    """Compute finite mean for a column, returning None instead of NaN/Inf when unavailable."""
    if col not in df.columns:
        return None
    series = pd.to_numeric(df[col], errors="coerce").dropna()
    if series.empty:
        return None
    val = float(series.mean())
    if not math.isfinite(val):
        return None
    return round(val, decimals)


def get_behavioral_summary(user_id: str, days: int = 14) -> Dict[str, Any]:
    """Retrieve statistical behavioral summary for an authorized user over recent days."""
    user_rows, err_resp, data_source = _resolve_user_telemetry(user_id, dataset="eng")
    if err_resp is not None or user_rows is None:
        return err_resp or {
            "user_id": user_id,
            "record_count": 0,
            "data_source": data_source,
            "error": "Unable to resolve telemetry.",
        }

    recent_df = user_rows.tail(days)
    count = len(recent_df)
    source_desc = describe_input_provenance(data_source)

    summary = {
        "user_id": user_id,
        "data_source": data_source,
        "training_data_source": TrainingDataProvenance.NOT_APPLICABLE.value,
        "personalization_scope": PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
        "window_days_requested": days,
        "records_analyzed": count,
        "date_range": {
            "start": str(recent_df["record_date"].iloc[0]),
            "end": str(recent_df["record_date"].iloc[-1]),
        },
        "averages": {
            "focus_duration_hours": _safe_mean(recent_df, "focus_duration_hours", 2),
            "sleep_hours": _safe_mean(recent_df, "sleep_hours", 2),
            "interruption_count": _safe_mean(recent_df, "interruption_count", 1),
            "work_session_duration_hours": _safe_mean(recent_df, "work_session_duration_hours", 2),
            "task_completion_rate": _safe_mean(recent_df, "task_completion_rate", 3),
            "perceived_stress": _safe_mean(recent_df, "perceived_stress", 2),
            "mood_score": _safe_mean(recent_df, "mood_score", 2),
            "actual_productivity_score": _safe_mean(recent_df, "productivity_score", 2),
        },
        "data_completeness": round(count / max(days, 1), 3),
        "limitations": f"Observational summary of {source_desc}; does not represent clinical evaluation.",
    }
    return summary


def detect_behavioral_drift(user_id: str, ref_window: int = 14, cmp_window: int = 7) -> Dict[str, Any]:
    """Evaluate longitudinal behavioral drift across features for a user using FDR control."""
    user_rows, err_resp, data_source = _resolve_user_telemetry(user_id, dataset="raw")
    if err_resp is not None or user_rows is None:
        return err_resp or {
            "user_id": user_id,
            "data_source": data_source,
            "error": "Unable to resolve telemetry.",
        }

    dates = sorted(user_rows["record_date"].unique())
    eval_date = dates[-1]

    cfg = DriftDetectionConfig(reference_window_days=ref_window, comparison_window_days=cmp_window)
    drift_res = detect_user_drift(user_rows, evaluation_date=str(eval_date), config=cfg)

    features_drifted = [
        {
            "feature": f.feature_name,
            "status": f.status.value,
            "effect_size_d": round(float(f.cohens_d), 3),
            "adjusted_p_value": round(float(f.p_value_adjusted), 4),
            "psi": round(float(f.psi), 3) if f.psi is not None else None,
        }
        for f in drift_res.feature_results.values()
        if f.status in [DriftStatus.STRONG_DRIFT, DriftStatus.TENTATIVE_DRIFT]
    ]

    result: Dict[str, Any] = {
        "user_id": user_id,
        "data_source": data_source,
        "training_data_source": TrainingDataProvenance.NOT_APPLICABLE.value,
        "personalization_scope": PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
        "evaluation_date": str(eval_date),
        "overall_status": drift_res.overall_status.value,
        "total_features_evaluated": len(drift_res.feature_results),
        "features_flagged_count": len(features_drifted),
        "flagged_features": features_drifted,
        "narrative": drift_res.summary_narrative,
        "safeguard_disclaimer": (
            f"Drift alerts reflect statistical distribution shifts across {describe_input_provenance(data_source)}, "
            "not clinical diagnoses."
        ),
    }
    if drift_res.overall_status == DriftStatus.INSUFFICIENT_DATA:
        result["insufficient_data"] = True
        result["error"] = drift_res.summary_narrative
    return result


def generate_recommendations(user_id: str) -> Dict[str, Any]:
    """Generate prioritized, evidence-based behavioral recommendations for a user."""
    user_rows, err_resp, data_source = _resolve_user_telemetry(user_id, dataset="raw")
    if err_resp is not None or user_rows is None:
        return err_resp or {
            "user_id": user_id,
            "data_source": data_source,
            "error": "Unable to resolve telemetry.",
        }

    dates = sorted(user_rows["record_date"].unique())
    eval_date = dates[-1]

    cfg = DriftDetectionConfig(reference_window_days=14, comparison_window_days=7)
    drift_res = detect_user_drift(user_rows, evaluation_date=str(eval_date), config=cfg)

    report = run_rec_engine(
        user_telemetry_df=user_rows,
        evaluation_date=str(eval_date),
        user_drift_report=drift_res,
        cluster_profile=None,
        data_source=data_source,
    )

    items = [
        {
            "id": r.recommendation_id,
            "category": r.category.value,
            "priority_score": round(float(r.priority_score), 3),
            "confidence": r.confidence.value,
            "title": r.title,
            "explanation": r.explanation,
            "proposed_action": r.proposed_action,
            "evidence": r.observed_evidence,
            "rationale": r.rationale,
            "limitations": r.limitations,
            "disclaimer": r.disclaimer,
        }
        for r in report.recommendations
    ]

    disclaimer_str = build_recommendation_disclaimer(data_source)
    rec_resp: Dict[str, Any] = {
        "user_id": user_id,
        "data_source": data_source,
        "training_data_source": TrainingDataProvenance.NOT_APPLICABLE.value,
        "personalization_scope": PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
        "evaluation_date": str(eval_date),
        "total_recommendations": len(items),
        "recommendations": items,
        "safeguard_notice": disclaimer_str,
    }
    if getattr(report, "insufficient_data", False):
        reason = (
            report.audit_summary.get("reason")
            if isinstance(getattr(report, "audit_summary", None), dict)
            else None
        )
        rec_resp["insufficient_data"] = True
        rec_resp["error_code"] = "INSUFFICIENT_DATA"
        rec_resp["error"] = reason or (
            "Insufficient historical telemetry to generate reliable behavioral recommendations."
        )
    return rec_resp


def run_what_if_simulation(
    user_id: str,
    modifications: Dict[str, float],
    task_type: str = "retrospective",
    parameter_mode: str = "relative",
) -> Dict[str, Any]:
    """Execute counterfactual what-if simulation for an authorized user under explicit feature changes."""
    if task_type not in ("retrospective", "forecasting"):
        return {
            "user_id": user_id,
            "task_type": task_type,
            "data_source": DataProvenance.UNKNOWN.value,
            "training_data_source": TrainingDataProvenance.UNKNOWN.value,
            "personalization_scope": PersonalizationScope.UNKNOWN.value,
            "error": f"Unsupported task_type: {task_type}. Must be 'retrospective' or 'forecasting'.",
        }
    if parameter_mode not in ("relative", "absolute"):
        parameter_mode = "relative"

    ctx = ToolExecutionContext.get_instance()
    training_source = _get_context_training_provenance(ctx)
    allowed_features = PREDICTOR_COLUMNS if task_type == "retrospective" else ctx.seq_features
    clean_mods, mod_err = _validate_simulation_modifications(modifications, allowed_features)
    if mod_err or clean_mods is None:
        return {
            "user_id": user_id,
            "task_type": task_type,
            "data_source": DataProvenance.UNKNOWN.value,
            "training_data_source": training_source,
            "personalization_scope": PersonalizationScope.UNKNOWN.value,
            "error": mod_err or "Invalid simulation modifications.",
        }

    user_rows, err_resp, data_source = _resolve_user_telemetry(user_id, dataset="eng")
    if err_resp is not None or user_rows is None:
        return err_resp or {
            "user_id": user_id,
            "data_source": data_source,
            "training_data_source": training_source,
            "personalization_scope": PersonalizationScope.UNKNOWN.value,
            "error": "Unable to resolve telemetry.",
        }

    personalization_scope = (
        PersonalizationScope.USER_OBSERVATIONS_AND_GLOBAL_MODEL.value
        if data_source != DataProvenance.UNKNOWN.value
        else PersonalizationScope.UNKNOWN.value
    )
    non_executed_scope = (
        PersonalizationScope.USER_OBSERVATIONS_ONLY.value
        if data_source != DataProvenance.UNKNOWN.value
        else PersonalizationScope.UNKNOWN.value
    )
    origin_date: Optional[str] = str(user_rows["record_date"].iloc[-1])

    if task_type == "retrospective":
        baseline_record = user_rows.iloc[-1].to_dict()
        sc = SimulationScenario(
            scenario_id=f"AGENT-SIM-{int(time.time())}",
            name="Agent Retrospective Simulation",
            task_type=SimulationTaskType.RETROSPECTIVE_ESTIMATION,
            modifications=clean_mods,
            is_relative=(parameter_mode != "absolute"),
            description="Agent-invoked retrospective counterfactual scenario.",
        )
        try:
            sim_res = ctx.simulator.simulate_retrospective(baseline_record, sc)
        except (ValueError, RuntimeError) as exc:
            return {
                "user_id": user_id,
                "task_type": "retrospective_estimation",
                "data_source": data_source,
                "training_data_source": TrainingDataProvenance.NOT_APPLICABLE.value,
                "personalization_scope": non_executed_scope,
                "error": str(exc),
            }
    else:
        baseline_seq, origin_date, seq_err = _extract_user_forecasting_sequence(
            user_rows,
            feature_names=ctx.seq_features,
            lookback=ctx.lookback,
        )
        if seq_err or baseline_seq is None:
            return {
                "user_id": user_id,
                "task_type": "future_forecasting",
                "latest_record_date": origin_date,
                "data_source": data_source,
                "training_data_source": TrainingDataProvenance.NOT_APPLICABLE.value,
                "personalization_scope": non_executed_scope,
                "insufficient_data": True,
                "error_code": "INSUFFICIENT_DATA",
                "error": seq_err or "Insufficient historical telemetry for forecasting simulation.",
            }

        sc = SimulationScenario(
            scenario_id=f"AGENT-SIM-FC-{int(time.time())}",
            name="Agent Forecasting Simulation",
            task_type=SimulationTaskType.FUTURE_FORECASTING,
            modifications=clean_mods,
            is_relative=(parameter_mode != "absolute"),
            description="Agent-invoked next-day prospective counterfactual scenario.",
        )
        try:
            sim_res = ctx.simulator.simulate_forecasting(
                baseline_sequence=baseline_seq,
                scenario=sc,
                feature_names=ctx.seq_features,
                origin_date=origin_date,
            )
        except (ValueError, RuntimeError) as exc:
            return {
                "user_id": user_id,
                "task_type": "future_forecasting",
                "data_source": data_source,
                "training_data_source": TrainingDataProvenance.NOT_APPLICABLE.value,
                "personalization_scope": non_executed_scope,
                "error": str(exc),
            }

    return {
        "user_id": user_id,
        "data_source": data_source,
        "training_data_source": training_source,
        "personalization_scope": personalization_scope,
        "task_type": str(getattr(sim_res.task_type, "value", sim_res.task_type)),
        "origin_date": origin_date,
        "baseline_prediction": round(float(sim_res.baseline_prediction), 2),
        "simulated_prediction": round(float(sim_res.simulated_prediction), 2),
        "prediction_delta": round(float(sim_res.prediction_delta), 2),
        "features_modified": sim_res.features_modified,
        "is_out_of_distribution": sim_res.is_out_of_distribution,
        "warnings": sim_res.warnings,
        "non_causal_disclaimer": sim_res.non_causal_disclaimer,
    }


def predict_productivity(user_id: str, task_type: str = "retrospective") -> Dict[str, Any]:
    """Generate baseline productivity prediction (retrospective estimation or prospective forecast)."""
    if task_type not in ("retrospective", "forecasting"):
        return {
            "user_id": user_id,
            "data_source": DataProvenance.UNKNOWN.value,
            "training_data_source": TrainingDataProvenance.UNKNOWN.value,
            "personalization_scope": PersonalizationScope.UNKNOWN.value,
            "error": f"Unsupported task_type: {task_type}",
        }

    ctx = ToolExecutionContext.get_instance()
    training_source = _get_context_training_provenance(ctx)
    user_rows, err_resp, data_source = _resolve_user_telemetry(user_id, dataset="eng")
    if err_resp is not None or user_rows is None:
        return err_resp or {
            "user_id": user_id,
            "data_source": data_source,
            "training_data_source": training_source,
            "personalization_scope": PersonalizationScope.UNKNOWN.value,
            "error": "Unable to resolve telemetry.",
        }

    personalization_scope = (
        PersonalizationScope.USER_OBSERVATIONS_AND_GLOBAL_MODEL.value
        if data_source != DataProvenance.UNKNOWN.value
        else PersonalizationScope.UNKNOWN.value
    )
    non_executed_scope = (
        PersonalizationScope.USER_OBSERVATIONS_ONLY.value
        if data_source != DataProvenance.UNKNOWN.value
        else PersonalizationScope.UNKNOWN.value
    )
    source_desc = describe_input_provenance(data_source)

    if task_type == "retrospective":
        latest_record = user_rows.iloc[-1:].copy()
        prep_res = ctx.retro_prep.transform(latest_record)
        pred = float(ctx.retro_model.predict(prep_res.X)[0])
        pred = float(np.clip(pred, 0.0, 100.0))
        return {
            "user_id": user_id,
            "data_source": data_source,
            "training_data_source": training_source,
            "personalization_scope": personalization_scope,
            "task_type": "retrospective_estimation",
            "origin_date": str(latest_record["record_date"].iloc[0]),
            "model_type": "LinearRegression (Milestone 4 Champion)",
            "predicted_productivity_score": round(pred, 2),
            "target_semantics": "Same-day retrospective productivity score estimation.",
            "limitations": (
                f"Associational estimate evaluated over {source_desc} using globally fitted model parameters "
                f"(training_data_source='{training_source}')."
            ),
        }

    baseline_seq, origin_date, seq_err = _extract_user_forecasting_sequence(
        user_rows,
        feature_names=ctx.seq_features,
        lookback=ctx.lookback,
    )
    if seq_err or baseline_seq is None:
        return {
            "user_id": user_id,
            "data_source": data_source,
            "training_data_source": TrainingDataProvenance.NOT_APPLICABLE.value,
            "personalization_scope": non_executed_scope,
            "task_type": "prospective_forecasting",
            "latest_record_date": origin_date,
            "insufficient_data": True,
            "error_code": "INSUFFICIENT_DATA",
            "error": seq_err or "Insufficient historical telemetry for prospective forecasting.",
        }

    X_scaled = ctx.simulator.forecasting_preprocessor.transform_X(baseline_seq)
    ctx.simulator.forecasting_model.eval()
    with torch.no_grad():
        t_base = torch.from_numpy(X_scaled).float()
        pred_scaled = ctx.simulator.forecasting_model(t_base).numpy().ravel()
        pred = float(ctx.simulator.forecasting_preprocessor.inverse_transform_y(pred_scaled)[0])
    pred = float(np.clip(pred, 0.0, 100.0))
    return {
        "user_id": user_id,
        "data_source": data_source,
        "training_data_source": training_source,
        "personalization_scope": personalization_scope,
        "task_type": "prospective_forecasting",
        "origin_date": origin_date,
        "model_type": "ProductivityLSTM (Milestone 5 Forecaster)",
        "predicted_next_day_score": round(pred, 2),
        "target_semantics": "Day-ahead prospective forecasting using strictly historical sequence.",
        "limitations": (
            f"Temporal forecast evaluated over {source_desc} using globally trained LSTM parameters "
            f"(training_data_source='{training_source}'); future observations were strictly isolated."
        ),
    }


# Registry of callable tools
TOOL_REGISTRY = {
    "get_behavioral_summary": get_behavioral_summary,
    "detect_behavioral_drift": detect_behavioral_drift,
    "generate_recommendations": generate_recommendations,
    "run_what_if_simulation": run_what_if_simulation,
    "predict_productivity": predict_productivity,
}

# Machine-readable schemas for LLM tool binding
TOOL_SCHEMAS = [
    {
        "name": "get_behavioral_summary",
        "description": "Retrieve observational behavioral summary statistics for an authorized user over recent days.",
        "parameters": {
            "type": "object",
            "properties": {
                "user_id": {
                    "type": "string",
                    "description": "Authenticated user identifier (or authorized synthetic demo persona in dev/demo mode).",
                },
                "days": {
                    "type": "integer",
                    "description": "Number of recent days to summarize (default: 14)",
                },
            },
            "required": ["user_id"],
        },
    },
    {
        "name": "detect_behavioral_drift",
        "description": "Evaluate longitudinal behavioral drift across 12 telemetry features using Mann-Whitney U test and FDR control.",
        "parameters": {
            "type": "object",
            "properties": {
                "user_id": {
                    "type": "string",
                    "description": "Authenticated user identifier (or authorized synthetic demo persona in dev/demo mode).",
                },
                "ref_window": {
                    "type": "integer",
                    "description": "Baseline reference window in days (default: 14)",
                },
                "cmp_window": {
                    "type": "integer",
                    "description": "Recent monitoring comparison window in days (default: 7)",
                },
            },
            "required": ["user_id"],
        },
    },
    {
        "name": "generate_recommendations",
        "description": "Generate prioritized, evidence-based operational behavioral recommendations.",
        "parameters": {
            "type": "object",
            "properties": {
                "user_id": {
                    "type": "string",
                    "description": "Authenticated user identifier (or authorized synthetic demo persona in dev/demo mode).",
                },
            },
            "required": ["user_id"],
        },
    },
    {
        "name": "run_what_if_simulation",
        "description": "Simulate counterfactual productivity changes for hypothetical behavioral modifications.",
        "parameters": {
            "type": "object",
            "properties": {
                "user_id": {
                    "type": "string",
                    "description": "Authenticated user identifier (or authorized synthetic demo persona in dev/demo mode).",
                },
                "modifications": {
                    "type": "object",
                    "description": (
                        "Dictionary of feature adjustments using canonical names: "
                        "sleep_hours, sleep_quality, focus_duration_hours, screen_time_hours, "
                        "work_session_duration_hours, inactivity_duration_hours, interruption_count, "
                        "tasks_planned, tasks_completed, perceived_stress, mood_score. "
                        "Use parameter_mode='relative' for deltas (e.g. {'sleep_hours': 0.5}) or "
                        "parameter_mode='absolute' for target values (e.g. {'sleep_hours': 8.0})."
                    ),
                },
                "parameter_mode": {
                    "type": "string",
                    "enum": ["relative", "absolute"],
                    "description": "Use 'relative' for baseline deltas (default) or 'absolute' for exact target values like 8.0 hours of sleep.",
                },
                "task_type": {
                    "type": "string",
                    "enum": ["retrospective", "forecasting"],
                    "description": "Prediction task to simulate: 'retrospective' (same-day regression) or 'forecasting' (next-day LSTM)",
                },
            },
            "required": ["user_id", "modifications"],
        },
    },
    {
        "name": "predict_productivity",
        "description": "Obtain baseline productivity score prediction for retrospective or prospective forecasting.",
        "parameters": {
            "type": "object",
            "properties": {
                "user_id": {
                    "type": "string",
                    "description": "Authenticated user identifier (or authorized synthetic demo persona in dev/demo mode).",
                },
                "task_type": {
                    "type": "string",
                    "enum": ["retrospective", "forecasting"],
                    "description": "Prediction task semantics: 'retrospective' or 'forecasting'",
                },
            },
            "required": ["user_id"],
        },
    },
]
