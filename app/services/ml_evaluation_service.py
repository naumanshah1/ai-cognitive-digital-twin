"""Read-only loader for evaluated ML pipeline metrics, splits, and dataset metadata."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def _load_json_safe(path: Path) -> Optional[Dict[str, Any]]:
    """Return parsed JSON object if present and valid; otherwise None."""
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def load_ml_evaluation_summary(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    """Assemble live ML evaluation metrics directly from pipeline-generated reports."""
    root = repo_root or _REPO_ROOT
    quality = _load_json_safe(root / "data" / "processed" / "data_quality_report.json")
    split = _load_json_safe(root / "data" / "processed" / "data_split_report.json")
    m3 = _load_json_safe(root / "research" / "experiments" / "milestone3" / "experiment_metadata.json")
    m4 = _load_json_safe(root / "research" / "experiments" / "milestone4" / "experiment_metadata.json")
    m5 = _load_json_safe(root / "research" / "experiments" / "milestone5" / "experiment_metadata.json")
    m6 = _load_json_safe(root / "research" / "experiments" / "milestone6" / "experiment_metadata.json")

    available = any(item is not None for item in (split, m3, m4, m5, m6))

    m3_dataset = (m3 or {}).get("dataset") or {}
    m4_dataset = (m4 or {}).get("dataset") or {}
    m4_feature_set = (m4 or {}).get("feature_set") or {}
    m5_feature_set = (m5 or {}).get("feature_set") or {}
    m6_config = (m6 or {}).get("detector_configuration") or {}

    dataset_summary: Optional[Dict[str, Any]] = None
    if quality or split or m3_dataset or m4_dataset:
        dataset_summary = {
            "total_rows": (
                (split or {}).get("total_rows")
                or m3_dataset.get("total_records")
                or (quality or {}).get("total_rows")
            ),
            "total_columns": (quality or {}).get("total_columns"),
            "valid_row_count": (quality or {}).get("valid_row_count"),
            "n_users": m3_dataset.get("n_users") or m4_dataset.get("n_users") or ((split or {}).get("train") or {}).get("user_count"),
            "n_days": m3_dataset.get("n_days") or m4_dataset.get("n_days"),
            "split_strategy": (split or {}).get("strategy") or ((m4 or {}).get("split") or {}).get("strategy"),
            "train": (split or {}).get("train"),
            "validation": (split or {}).get("validation"),
            "test": (split or {}).get("test"),
            "train_ratio": (split or {}).get("train_ratio"),
            "val_ratio": (split or {}).get("val_ratio"),
            "test_ratio": (split or {}).get("test_ratio"),
            "date_overlap_detected": (split or {}).get("date_overlap_detected"),
            "regression_feature_count": m4_feature_set.get("feature_count"),
            "regression_features": m4_feature_set.get("features") or [],
            "sequence_feature_count": m5_feature_set.get("num_features"),
            "sequence_features": m5_feature_set.get("features") or [],
            "monitored_drift_features": (m6 or {}).get("monitored_features") or [],
        }

    regression_summary: Optional[Dict[str, Any]] = None
    if m4:
        candidates: List[Dict[str, Any]] = []
        for c in m4.get("candidate_evaluations") or []:
            importances = c.get("coefficients_or_importances") or {}
            top_features = sorted(
                ((k, float(v)) for k, v in importances.items()),
                key=lambda item: abs(item[1]),
                reverse=True,
            )[:6]
            candidates.append(
                {
                    "model_name": c.get("model_name"),
                    "model_type": c.get("model_type"),
                    "train_metrics": c.get("train_metrics"),
                    "val_metrics": c.get("val_metrics"),
                    "test_metrics": c.get("test_metrics"),
                    "top_features": [{"feature": k, "weight": v} for k, v in top_features],
                }
            )
        m4_sel = m4.get("model_selection") or {}
        regression_summary = {
            "timestamp_utc": m4.get("timestamp_utc"),
            "selected_model": m4_sel.get("selected_model"),
            "selection_criterion": m4_sel.get("criterion"),
            "validation_metrics": m4_sel.get("validation_metrics"),
            "test_metrics": m4_sel.get("test_metrics"),
            "oracle_benchmark_test": ((m4.get("baselines") or {}).get("oracle_benchmark_test")),
            "candidates": candidates,
        }

    temporal_summary: Optional[Dict[str, Any]] = None
    if m5:
        m5_candidates = []
        raw_cands = m5.get("candidate_evaluations") or {}
        for key in ("training_mean", "persistence", "lagged_ridge", "lstm_l7", "lstm_l14"):
            entry = raw_cands.get(key)
            if isinstance(entry, dict):
                m5_candidates.append(
                    {
                        "key": key,
                        "name": entry.get("name"),
                        "val_metrics": entry.get("val_metrics"),
                        "test_metrics": entry.get("test_metrics"),
                        "hyperparameters": entry.get("hyperparameters") or {},
                    }
                )
        m5_sel = m5.get("model_selection") or {}
        temporal_summary = {
            "timestamp_utc": m5.get("timestamp_utc"),
            "task_definition": m5.get("task_definition") or {},
            "sequence_counts": m5.get("sequence_counts") or {},
            "selected_model": m5_sel.get("selected_model"),
            "criterion": m5_sel.get("criterion"),
            "val_metrics": m5_sel.get("val_metrics"),
            "test_metrics": m5_sel.get("test_metrics"),
            "lstm_beats_baselines": m5_sel.get("lstm_beats_baselines"),
            "candidates": m5_candidates,
        }

    clustering_summary: Optional[Dict[str, Any]] = None
    if m3:
        daily = m3.get("experiment_a_daily") or {}
        user_lvl = m3.get("experiment_b_user_level") or {}
        clustering_summary = {
            "timestamp_utc": m3.get("timestamp_utc"),
            "daily": {
                "features": daily.get("features") or [],
                "candidate_k_evaluations": daily.get("candidate_k_evaluations") or [],
                "metric_optimal_k2": daily.get("metric_optimal_k2"),
                "exploratory_operational_k3": daily.get("exploratory_k3") or daily.get("exploratory_operational_k3"),
            },
            "user_level": {
                "features": user_lvl.get("features") or [],
                "candidate_k_evaluations": user_lvl.get("candidate_k_evaluations") or [],
                "primary_selected_k2": user_lvl.get("primary_selected_k2"),
                "exploratory_k3": user_lvl.get("exploratory_k3"),
            },
        }

    drift_summary: Optional[Dict[str, Any]] = None
    if m6:
        drift_summary = {
            "timestamp_utc": m6.get("timestamp_utc"),
            "cohort": m6.get("cohort") or {},
            "detector_configuration": m6_config,
            "scenarios_evaluated": m6.get("scenarios_evaluated") or {},
        }

    return {
        "available": available,
        "dataset": dataset_summary,
        "regression": regression_summary,
        "temporal_lstm": temporal_summary,
        "clustering": clustering_summary,
        "drift": drift_summary,
    }
