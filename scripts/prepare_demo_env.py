"""Reproducible synthetic demonstration environment preparation script.

Uses the repository's deterministic synthetic telemetry generator
(`app.services.synthetic_data.generate_synthetic_data`) and ingests records
through the live FastAPI authentication and telemetry APIs into PostgreSQL.

This script never prints passwords or tokens and never modifies unrelated
user accounts.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import getpass
import json
import math
import os
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional

import httpx
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.services.synthetic_data import DEFAULT_SEED, generate_synthetic_data


def _safe_optional_int(value: Any) -> Optional[int]:
    if value is None or pd.isna(value):
        return None
    return int(value)


def _safe_float(value: Any) -> float:
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"Non-finite synthetic value encountered: {value}")
    return round(num, 2)


def build_synthetic_demo_payloads(
    days: int = 28,
    seed: int = DEFAULT_SEED,
    scenario: str = "focus_drop",
) -> List[Dict[str, Any]]:
    """Generate recent-dated synthetic observations aligned with TelemetryRecordInput."""
    today_utc = datetime.now(timezone.utc).date()
    start_date = (today_utc - timedelta(days=days - 1)).isoformat()

    df = generate_synthetic_data(
        n_users=1,
        n_days=days,
        start_date=start_date,
        seed=seed,
        scenario=scenario,
    )

    records: List[Dict[str, Any]] = []
    for _, row in df.iterrows():
        rec_date = str(row["record_date"])
        obs_dt = datetime.fromisoformat(f"{rec_date}T18:00:00+00:00")
        focus_hrs = _safe_float(row["focus_duration_hours"])
        work_hrs = max(focus_hrs, _safe_float(row["work_session_duration_hours"]))
        inactivity_hrs = min(work_hrs, _safe_float(row["inactivity_duration_hours"]))
        tasks_planned = int(row["tasks_planned"])
        tasks_completed = min(tasks_planned, int(row["tasks_completed"]))

        records.append({
            "event_id": f"synth_demo_s{seed}_{scenario}_{rec_date}",
            "observed_at": obs_dt.isoformat(),
            "record_date": rec_date,
            "sleep_hours": _safe_float(row["sleep_hours"]),
            "sleep_quality": _safe_optional_int(row["sleep_quality"]),
            "focus_duration_hours": focus_hrs,
            "screen_time_hours": _safe_float(row["screen_time_hours"]),
            "tasks_planned": tasks_planned,
            "tasks_completed": tasks_completed,
            "task_difficulty_avg": _safe_float(row["task_difficulty_avg"]),
            "work_session_duration_hours": round(work_hrs, 2),
            "inactivity_duration_hours": round(inactivity_hrs, 2),
            "interruption_count": int(row["interruption_count"]),
            "mood_score": _safe_optional_int(row["mood_score"]),
            "perceived_stress": _safe_optional_int(row["perceived_stress"]),
            "productivity_score": _safe_float(row["productivity_score"]),
        })
    return records


def _register_or_login(
    client: httpx.Client,
    *,
    email: str,
    username: str,
    display_name: str,
    password: str,
) -> Dict[str, Any]:
    reg_resp = client.post(
        "/api/v1/auth/register",
        json={
            "name": display_name,
            "display_name": display_name,
            "username": username,
            "email": email,
            "password": password,
        },
    )
    if reg_resp.status_code == 201:
        data = reg_resp.json()
        return {"action": "registered", "user": data["user"], "token": data["token"]}

    if reg_resp.status_code == 409:
        login_resp = client.post(
            "/api/v1/auth/login",
            json={"email_or_username": email, "password": password},
        )
        if login_resp.status_code != 200:
            raise RuntimeError(
                f"Demo user '{email}' already exists, and login returned HTTP {login_resp.status_code}. "
                "Provide the matching password via --demo-password / DEMO_USER_PASSWORD."
            )
        data = login_resp.json()
        return {"action": "logged_in_existing", "user": data["user"], "token": data["token"]}

    raise RuntimeError(f"Failed to register '{email}': HTTP {reg_resp.status_code} {reg_resp.text}")


def _promote_admin_local(admin_email: str) -> str:
    """Explicit opt-in local PostgreSQL promotion for a pre-registered demo admin account."""
    from sqlalchemy import select
    from sqlalchemy.orm import Session
    from app.db.models.user import User
    from app.db.session import get_engine

    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.email == admin_email.strip().lower()))
        if user is None:
            raise RuntimeError(f"Admin account '{admin_email}' not found in configured database.")
        user.role = "admin"
        user.is_active = True
        session.commit()
        return user.id


def _assert_finite_json(obj: Any, path: str = "root") -> None:
    if isinstance(obj, float) and not math.isfinite(obj):
        raise ValueError(f"Non-finite float at {path}: {obj}")
    if isinstance(obj, dict):
        for k, v in obj.items():
            _assert_finite_json(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _assert_finite_json(item, f"{path}[{idx}]")


def verify_cross_module_consistency(
    client: httpx.Client,
    token: str,
    expected_min_records: int,
) -> Dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"}

    tel = client.get("/api/v1/telemetry?limit=100", headers=headers)
    tel.raise_for_status()
    tel_json = tel.json()

    ins30 = client.get("/api/v1/telemetry/insights?days=30", headers=headers)
    ins30.raise_for_status()
    ins30_json = ins30.json()

    ins14 = client.get("/api/v1/telemetry/insights?days=14", headers=headers)
    ins14.raise_for_status()
    ins14_json = ins14.json()

    drift = client.get("/api/v1/telemetry/drift?reference_days=14&comparison_days=7", headers=headers)
    drift.raise_for_status()
    drift_json = drift.json()

    recs = client.get("/api/v1/telemetry/recommendations?monitoring_days=7&reference_days=14", headers=headers)
    recs.raise_for_status()
    recs_json = recs.json()

    base = client.get("/api/v1/telemetry/simulation/baseline", headers=headers)
    base.raise_for_status()
    base_json = base.json()
    base_inputs = base_json.get("baseline_inputs") or {}

    target_focus = round(float(base_inputs.get("focus_duration_hours", 4.0)) + 1.0, 2)
    base_work = float(base_inputs.get("work_session_duration_hours", 7.0))
    target_work = round(max(base_work, target_focus + 0.5), 2)
    target_interr = max(0, int(base_inputs.get("interruption_count", 2)) - 1)

    sim = client.post(
        "/api/v1/telemetry/simulate",
        headers=headers,
        json={
            "task_type": "retrospective",
            "parameter_mode": "absolute",
            "modifications": {
                "focus_duration_hours": min(16.0, target_focus),
                "work_session_duration_hours": min(16.0, target_work),
                "interruption_count": target_interr,
            },
        },
    )
    sim.raise_for_status()
    sim_json = sim.json()

    hist = client.get("/api/v1/agent/history?limit=10&offset=0", headers=headers)
    hist.raise_for_status()
    hist_json = hist.json()

    for label, payload in [
        ("telemetry", tel_json),
        ("insights_30d", ins30_json),
        ("insights_14d", ins14_json),
        ("drift", drift_json),
        ("recommendations", recs_json),
        ("simulation_baseline", base_json),
        ("simulation", sim_json),
        ("history", hist_json),
    ]:
        _assert_finite_json(payload, label)

    total_records = int(tel_json["total"])
    if total_records < expected_min_records:
        raise RuntimeError(f"Expected >= {expected_min_records} records, got {total_records}")

    # Verify cross-module consistency across telemetry, insights, drift, recommendations, simulation
    if int(ins30_json["total_available_records"]) != total_records:
        raise RuntimeError("Insights total_available_records mismatch against persisted telemetry count.")
    if int(drift_json["total_available_records"]) != total_records:
        raise RuntimeError("Drift total_available_records mismatch against persisted telemetry count.")
    if int(recs_json["total_available_records"]) != total_records:
        raise RuntimeError("Recommendations total_available_records mismatch against persisted telemetry count.")
    if int(base_json["total_available_records"]) != total_records:
        raise RuntimeError("Simulation baseline total_available_records mismatch against persisted telemetry count.")

    avg_prod = ins30_json["summary"]["productivity_score"]
    if avg_prod is None or not (0.0 <= float(avg_prod) <= 100.0):
        raise RuntimeError(f"Unexpected productivity_score scale: {avg_prod}")

    for name, src in [
        ("insights_14d", ins14_json.get("data_source")),
        ("drift", drift_json.get("data_source")),
        ("recommendations", recs_json.get("data_source")),
        ("simulation", sim_json.get("data_source")),
    ]:
        if src != "real_user_telemetry":
            raise RuntimeError(f"Unexpected data_source '{src}' in module '{name}'")

    return {
        "telemetry_total": total_records,
        "insights_30d_records": ins30_json["records_analyzed"],
        "insights_30d_avg_productivity": avg_prod,
        "insights_30d_avg_focus_hours": ins30_json["summary"]["focus_duration_hours"],
        "insights_14d_records": ins14_json["records_analyzed"],
        "insights_date_range": ins30_json.get("date_range"),
        "insights_data_source": ins14_json["data_source"],
        "drift_status": drift_json["overall_status"],
        "drift_drifted_features_count": drift_json["drifted_features_count"],
        "drift_strong_features": drift_json["strong_drift_features"],
        "drift_total_records": drift_json["total_available_records"],
        "drift_data_source": drift_json["data_source"],
        "recommendations_count": len(recs_json["recommendations"]),
        "recommendations_data_source": recs_json["data_source"],
        "simulation_origin_date": base_json["origin_date"],
        "simulation_baseline_prediction": sim_json["baseline_prediction"],
        "simulation_simulated_prediction": sim_json["simulated_prediction"],
        "simulation_prediction_delta": sim_json["prediction_delta"],
        "simulation_data_source": sim_json["data_source"],
        "simulation_training_data_source": sim_json["training_data_source"],
        "agent_history_total": hist_json["total"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare reproducible synthetic PostgreSQL demo environment.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="Running FastAPI base URL")
    parser.add_argument("--days", type=int, default=28, help="Synthetic demo days to generate (default: 28)")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="Synthetic RNG seed (default: 42)")
    parser.add_argument("--scenario", default="focus_drop", choices=("baseline", "focus_drop", "stress_spike"))
    parser.add_argument("--demo-email", default="demo.presenter@cognitivetwin.local")
    parser.add_argument("--demo-username", default="demo_presenter_s42")
    parser.add_argument("--demo-display-name", default="Synthetic Demo Presenter (Seed 42)")
    parser.add_argument("--demo-password", default=None, help="Or set DEMO_USER_PASSWORD env var")
    parser.add_argument("--admin-email", default=None, help="Optional demo admin email to register/verify")
    parser.add_argument("--admin-password", default=None, help="Or set DEMO_ADMIN_PASSWORD env var")
    parser.add_argument("--promote-admin-local", action="store_true", help="Promote --admin-email role to admin via local DB")
    parser.add_argument("--run-live-agent", action="store_true", help="Execute one live /api/v1/agent/run turn for demo user")
    parser.add_argument("--agent-goal", default="Analyze my recent productivity patterns and drift over the last 14 days, and suggest prioritized actions.")
    args = parser.parse_args()

    demo_password = args.demo_password or os.environ.get("DEMO_USER_PASSWORD")
    if not demo_password:
        demo_password = getpass.getpass(f"Password for demo user '{args.demo_email}': ")
    if not demo_password or len(demo_password) < 8:
        raise SystemExit("Error: demo password must be at least 8 characters.")

    with httpx.Client(base_url=args.base_url.rstrip("/"), timeout=60.0) as client:
        ready = client.get("/health/ready")
        if ready.status_code != 200:
            raise SystemExit(f"Backend readiness check failed: HTTP {ready.status_code} {ready.text}")
        ready_json = ready.json()
        db_dialect = ready_json.get("components", {}).get("database", {}).get("dialect")

        demo_auth = _register_or_login(
            client,
            email=args.demo_email,
            username=args.demo_username,
            display_name=args.demo_display_name,
            password=demo_password,
        )
        demo_token = demo_auth["token"]

        payloads = build_synthetic_demo_payloads(days=args.days, seed=args.seed, scenario=args.scenario)
        ingested_total = 0
        dedup_total = 0
        last_status = 200
        for idx in range(0, len(payloads), 100):
            chunk = payloads[idx : idx + 100]
            ingest_resp = client.post(
                "/api/v1/telemetry/batch",
                headers={"Authorization": f"Bearer {demo_token}"},
                json={"records": chunk},
            )
            ingest_resp.raise_for_status()
            last_status = ingest_resp.status_code
            body = ingest_resp.json()
            ingested_total += int(body.get("ingested_count", 0))
            dedup_total += int(body.get("duplicate_count", 0))

        agent_summary: Optional[Dict[str, Any]] = None
        if args.run_live_agent:
            ag_resp = client.post(
                "/api/v1/agent/run",
                headers={"Authorization": f"Bearer {demo_token}"},
                json={"goal": args.agent_goal},
            )
            ag_resp.raise_for_status()
            ag_json = ag_resp.json()
            agent_summary = {
                "request_id": ag_json["request_id"],
                "status": ag_json["status"],
                "execution_mode": ag_json["execution_mode"],
                "provider": ag_json["provider"],
                "model": ag_json["model"],
                "verification_status": ag_json["verification"].get("verification_status"),
                "data_source": ag_json["data_source"],
                "findings_count": len(ag_json["findings"]),
            }

        consistency = verify_cross_module_consistency(client, demo_token, expected_min_records=args.days)

        admin_summary: Optional[Dict[str, Any]] = None
        if args.admin_email:
            admin_password = args.admin_password or os.environ.get("DEMO_ADMIN_PASSWORD")
            if not admin_password:
                admin_password = getpass.getpass(f"Password for demo admin '{args.admin_email}': ")
            admin_auth = _register_or_login(
                client,
                email=args.admin_email,
                username="admin_presenter",
                display_name="Demo System Administrator",
                password=admin_password,
            )
            if args.promote_admin_local:
                _promote_admin_local(args.admin_email)
                relogin = client.post(
                    "/api/v1/auth/login",
                    json={"email_or_username": args.admin_email, "password": admin_password},
                )
                relogin.raise_for_status()
                admin_auth["token"] = relogin.json()["token"]
                admin_auth["user"] = relogin.json()["user"]
            admin_ov = client.get("/api/v1/admin/overview", headers={"Authorization": f"Bearer {admin_auth['token']}"})
            admin_summary = {
                "user_id": admin_auth["user"]["id"],
                "email": admin_auth["user"]["email"],
                "role": admin_auth["user"]["role"],
                "admin_overview_status": admin_ov.status_code,
            }

    print(json.dumps({
        "backend_ready": ready_json.get("status"),
        "database_dialect": db_dialect,
        "demo_user": {
            "action": demo_auth["action"],
            "id": demo_auth["user"]["id"],
            "email": demo_auth["user"]["email"],
            "display_name": demo_auth["user"]["display_name"],
        },
        "telemetry_ingest": {
            "status_code": last_status,
            "ingested_count": ingested_total,
            "deduplicated_count": dedup_total,
            "synthetic_seed": args.seed,
            "synthetic_scenario": args.scenario,
            "days": args.days,
        },
        "live_agent_execution": agent_summary,
        "cross_module_consistency": consistency,
        "admin_account": admin_summary,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
