"""Integration test for Milestone 7 end-to-end execution.

Verifies that run_milestone7_experiments executes seamlessly on a compact fixture,
generates the markdown research report, metadata JSON, and diagnostic plots,
and returns deterministic output structures.
"""

import hashlib
import json
from pathlib import Path
import pytest

from scripts.run_milestone7 import run_milestone7_experiments

REPO_ROOT = Path(__file__).resolve().parent.parent


def _file_sha256_if_exists(path: Path) -> bytes | None:
    if not path.exists():
        return None
    return hashlib.sha256(path.read_bytes()).digest()


def test_milestone7_end_to_end_pipeline_execution(tmp_path, monkeypatch):
    """Verify that Milestone 7 runs end to end inside tmp_path without modifying repo artifacts."""
    repo_exp_dir = REPO_ROOT / "research" / "experiments" / "milestone7"
    before_meta_hash = _file_sha256_if_exists(repo_exp_dir / "experiment_metadata.json")
    before_report_hash = _file_sha256_if_exists(repo_exp_dir / "recommendation_simulation_report.md")

    # Confine relative output paths to temporary directory
    exp_dir = tmp_path / "research" / "experiments" / "milestone7"
    results_dir = exp_dir / "results"
    exp_dir.mkdir(parents=True, exist_ok=True)
    results_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.chdir(tmp_path)

    # Run on a compact cohort (3 users, 35 days) for fast deterministic integration test
    metadata = run_milestone7_experiments(n_users=3, n_days=35, seed=42)

    assert isinstance(metadata, dict)
    assert metadata["milestone"] == "Milestone 7 — Recommendations & What-If Simulation"
    assert metadata["cohort"]["users_count"] == 3

    # Check recommendation engine metadata
    rec_meta = metadata["recommendation_engine"]
    assert "total_recommendations_generated" in rec_meta
    assert isinstance(rec_meta["category_distribution"], dict)

    # Check simulation engine metadata
    sim_meta = metadata["simulation_engine"]
    assert "retrospective_scenarios" in sim_meta
    assert len(sim_meta["retrospective_scenarios"]) >= 5
    assert "forecasting_scenario" in sim_meta

    # Check generated report and metadata on standard paths
    report_file = Path("research/experiments/milestone7/recommendation_simulation_report.md")
    metadata_file = Path("research/experiments/milestone7/experiment_metadata.json")

    assert report_file.exists(), f"Report file {report_file} was not generated."
    assert metadata_file.exists(), f"Metadata file {metadata_file} was not generated."

    report_content = report_file.read_text(encoding="utf-8")
    assert "# Behavioural Recommendations and What-If Simulation" in report_content
    assert "Priority" in report_content
    assert "Non-Diagnostic Framing" in report_content

    # Check diagnostic plots inside isolated tmp_path
    assert (exp_dir / "results" / "recommendations_by_category.png").exists()
    assert (exp_dir / "results" / "simulated_productivity_deltas.png").exists()
    assert (exp_dir / "results" / "what_if_sensitivity_tornado.png").exists()

    # Verify checked-in repository Milestone 7 artifacts were untouched
    assert _file_sha256_if_exists(repo_exp_dir / "experiment_metadata.json") == before_meta_hash
    assert _file_sha256_if_exists(repo_exp_dir / "recommendation_simulation_report.md") == before_report_hash


def test_milestone7_repeated_runs_are_deterministic(tmp_path, monkeypatch):
    """Verify two isolated Milestone 7 runs with identical seed produce identical forecasting deltas."""
    import torch

    repo_exp_dir = REPO_ROOT / "research" / "experiments" / "milestone7"
    before_meta_hash = _file_sha256_if_exists(repo_exp_dir / "experiment_metadata.json")

    run1_dir = tmp_path / "run1"
    run2_dir = tmp_path / "run2"
    run1_dir.mkdir(parents=True, exist_ok=True)
    run2_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.chdir(run1_dir)
    meta1 = run_milestone7_experiments(n_users=3, n_days=35, seed=42)

    # Disturb global PyTorch RNG between runs to confirm isolation
    _ = torch.randn(32)

    monkeypatch.chdir(run2_dir)
    meta2 = run_milestone7_experiments(n_users=3, n_days=35, seed=42)

    assert meta1["simulation_engine"]["sample_baseline_score"] == meta2["simulation_engine"]["sample_baseline_score"]
    assert meta1["simulation_engine"]["retrospective_scenarios"] == meta2["simulation_engine"]["retrospective_scenarios"]
    assert meta1["simulation_engine"]["forecasting_scenario"] == meta2["simulation_engine"]["forecasting_scenario"]
    assert meta1["recommendation_engine"] == meta2["recommendation_engine"]
    assert _file_sha256_if_exists(repo_exp_dir / "experiment_metadata.json") == before_meta_hash
