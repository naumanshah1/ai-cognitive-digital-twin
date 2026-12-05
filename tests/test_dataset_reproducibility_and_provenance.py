"""Regression tests for Milestone 2.5.2 dataset provenance, script execution, and artifact integrity."""

import importlib
import json
from pathlib import Path

from app.agent.models import DataProvenance, TrainingDataProvenance
from app.agent.tools import ToolExecutionContext

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_milestone3_to_5_runners_import_cleanly():
    """Verify repaired Milestone 3-5 runner scripts import without missing typing names."""
    m3 = importlib.import_module("scripts.run_milestone3")
    m4 = importlib.import_module("scripts.run_milestone4")
    m5 = importlib.import_module("scripts.run_milestone5")
    assert callable(m3.run_milestone3_experiments)
    assert callable(m4.run_milestone4_experiments)
    assert callable(m5.run_milestone5_experiments)


def test_milestone7_checked_in_benchmark_restored_to_50_users_90_days():
    """Ensure checked-in Milestone 7 metadata reflects the official 50-user x 90-day benchmark."""
    meta_path = REPO_ROOT / "research" / "experiments" / "milestone7" / "experiment_metadata.json"
    report_path = REPO_ROOT / "research" / "experiments" / "milestone7" / "recommendation_simulation_report.md"
    assert meta_path.exists()
    assert report_path.exists()

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assert meta["cohort"]["users_count"] == 50
    assert meta["cohort"]["days_count"] == 90
    assert meta["seed"] == 42
    assert "across 50 users" in report_path.read_text(encoding="utf-8")


def test_dataset_provenance_docs_match_live_runtime_and_offline_distinction():
    """Verify technical docs accurately describe offline artifacts vs. live ToolExecutionContext training."""
    prov_doc = (REPO_ROOT / "research" / "experiments" / "dataset_provenance.md").read_text(encoding="utf-8")
    dict_doc = (REPO_ROOT / "research" / "experiments" / "data_dictionary.md").read_text(encoding="utf-8")
    proto_doc = (REPO_ROOT / "research" / "experiments" / "experiment_protocol.md").read_text(encoding="utf-8")
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")

    for doc in (prov_doc, dict_doc, proto_doc, readme):
        assert "ToolExecutionContext" in doc
        assert "lookback=7" in doc
        assert "hidden_dim=32" in doc
        assert "epochs=5" in doc
        assert ".joblib" in doc
        assert ".pt" in doc
        assert "synthetic_cohort" in doc
        assert "real_user_telemetry" in doc

    assert "data/synthetic/behavioral_records.csv" in prov_doc
    assert "data/processed/" in prov_doc
    assert "frontend/src/services/demoData.ts" in prov_doc
    assert "behavioral_telemetry" in prov_doc


def test_runtime_and_input_provenance_constants_remain_distinct():
    """Confirm runtime training provenance remains synthetic_cohort even when inputs are real telemetry."""
    ctx = ToolExecutionContext.get_instance()
    assert ctx.training_data_source == TrainingDataProvenance.SYNTHETIC_COHORT.value
    assert ctx.training_data_source != DataProvenance.REAL_USER_TELEMETRY.value
    assert ctx.lookback == 7
