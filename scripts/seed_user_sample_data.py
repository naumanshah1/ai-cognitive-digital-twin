"""Seed an idempotent 30-day realistic sample dataset for an existing user account.

Records are tagged strictly with ``data_source='synthetic_demo'`` so the UI can distinguish
them from live ``user_reported`` check-ins and remove them cleanly without touching real logs.
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
import math
import random
import sys
import uuid
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.telemetry import BehavioralTelemetryRecord
from app.db.models.user import User
from app.db.session import get_engine


_MOOD_POOL_HIGH = ["Focused", "Energized", "Calm"]
_MOOD_POOL_MID = ["Steady", "Neutral", "Calm"]
_MOOD_POOL_LOW = ["Tired", "Distracted", "Stressed"]
_DISTRACTION_POOL = [
    None,
    "Slack & chat pings",
    "Ad-hoc meetings",
    "Phone notifications",
    "Context switching across tasks",
    None,
]
_NOTES_HIGH = [
    "Quiet morning block helped finish deep tasks cleanly.",
    "Protected two focus sprints before afternoon check-ins.",
    "Well rested and paced breaks between sessions.",
]
_NOTES_MID = [
    "Balanced day overall with steady afternoon momentum.",
    "Wrapped core items before closing laptop on time.",
    "Moderate meeting load, kept evening screen time lighter.",
]
_NOTES_LOW = [
    "Slept a bit short; needed shorter blocks and extra breaks.",
    "More interruptions than usual in the late afternoon.",
    "Heavy screen day, winding down earlier tonight.",
]


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def seed_user_sample_data(
    db: Session,
    email: str,
    days: int = 30,
    seed: int = 2026,
    end_date: date | None = None,
) -> dict[str, int]:
    """Seed ``days`` consecutive synthetic demo records ending yesterday (or ``end_date``)."""
    user = db.execute(select(User).where(func.lower(User.email) == email.strip().lower())).scalar_one_or_none()
    if user is None:
        raise LookupError(f"User with email '{email}' was not found in database.")

    rng = random.Random(seed)
    anchor_end = end_date or (datetime.now(timezone.utc).date() - timedelta(days=1))
    start_day = anchor_end - timedelta(days=days - 1)

    created_count = 0
    updated_count = 0
    skipped_user_reported = 0

    now = datetime.now(timezone.utc)
    for idx in range(days):
        rec_date = start_day + timedelta(days=idx)
        wd = rec_date.weekday()
        is_weekend = wd >= 5

        # Gentle 30-day cycle + realistic late-window sprint crunch so trends, drift, and suggestions are populated
        progress_factor = idx / max(1, days - 1)
        dip_day = idx in {4, 11, 18, 22} or idx >= days - 3
        peak_day = idx in {6, 9, 15, 21} and idx < days - 5

        base_sleep = 7.9 if is_weekend else 7.1
        if dip_day:
            base_sleep -= 1.05
        elif peak_day:
            base_sleep += 0.55
        sleep_hours = round(_clamp(base_sleep + rng.uniform(-0.35, 0.35), 5.2, 9.2), 1)
        sleep_quality = int(_clamp(round((sleep_hours - 4.4) * 1.1), 1, 5))

        base_focus = 2.6 if is_weekend else (4.6 if wd in (1, 2) else 4.2)
        base_focus += 0.7 * progress_factor
        if sleep_hours < 6.5:
            base_focus -= 1.1
        if dip_day:
            base_focus -= 0.75
        elif peak_day:
            base_focus += 0.9
        focus_hours = round(_clamp(base_focus + rng.uniform(-0.35, 0.35), 1.5, 7.2), 1)

        base_screen = 5.4 if is_weekend else 7.4 - 0.4 * progress_factor
        if dip_day:
            base_screen += 2.0
        elif peak_day:
            base_screen -= 1.0
        screen_time = round(_clamp(base_screen + rng.uniform(-0.4, 0.4), 3.5, 11.5), 1)

        sprint_overhead = idx >= days - 6
        breaks_count = 2 if dip_day else (4 if peak_day else rng.choice([2, 3, 3, 4]))
        inactivity_hours = round(min(3.0, breaks_count * 0.25 + (0.9 if sprint_overhead else 0.0)), 2)
        extra_session_hrs = 2.1 if sprint_overhead else (0.6 if not is_weekend else 0.3)
        work_session = round(_clamp(focus_hours + inactivity_hours + extra_session_hrs, focus_hours, 12.0), 2)
        inactivity_hours = min(inactivity_hours, work_session)

        tasks_planned = rng.choice([3, 4]) if is_weekend else rng.choice([5, 6, 6, 7])
        completion_base = 0.68 + 0.14 * progress_factor + (0.14 if peak_day else 0.0) - (0.24 if dip_day else 0.0)
        if sleep_hours >= 7.3:
            completion_base += 0.06
        if breaks_count >= 2:
            completion_base += 0.04
        tasks_completed = int(_clamp(round(tasks_planned * _clamp(completion_base, 0.3, 1.0)), 1, tasks_planned))

        energy_raw = 5.5 + (sleep_hours - 6.8) * 1.3 + (1.2 if peak_day else 0.0) - (2.1 if dip_day else 0.0) - (0.35 * max(0.0, screen_time - 7.5))
        energy_level = int(_clamp(round(energy_raw + rng.uniform(-0.4, 0.4)), 2, 10))

        stress_raw = 4.8 - (sleep_hours - 7.0) * 0.8 + (2.4 if dip_day else 0.0) - (1.2 if peak_day else 0.0) + (0.4 * max(0.0, screen_time - 7.8))
        stress_level_10 = int(_clamp(round(stress_raw + rng.uniform(-0.4, 0.4)), 1, 9))

        if dip_day or energy_level <= 4:
            mood_label = rng.choice(_MOOD_POOL_LOW)
            note = rng.choice(_NOTES_LOW)
        elif energy_level >= 7 and stress_level_10 <= 4:
            mood_label = rng.choice(_MOOD_POOL_HIGH)
            note = rng.choice(_NOTES_HIGH)
        else:
            mood_label = rng.choice(_MOOD_POOL_MID)
            note = rng.choice(_NOTES_MID)

        mood_score = int(_clamp(round(energy_level / 2.0), 1, 5))
        perceived_stress = int(_clamp((stress_level_10 + 1) // 2, 1, 5))
        distraction = rng.choice(_DISTRACTION_POOL) if (dip_day or sprint_overhead or stress_level_10 >= 5) else (rng.choice(_DISTRACTION_POOL[:3]) if rng.random() < 0.35 else None)
        interruption_count = int(_clamp(breaks_count + (5 if sprint_overhead else (4 if dip_day else (2 if distraction else 1))), 0, 20))

        completion_ratio = tasks_completed / max(1, tasks_planned)
        focus_ratio = min(1.0, focus_hours / 6.0)
        productivity_score = round(
            _clamp(
                100.0
                * (
                    0.44 * completion_ratio
                    + 0.31 * focus_ratio
                    + 0.15 * (energy_level / 10.0)
                    + 0.10 * ((11 - stress_level_10) / 10.0)
                ),
                12.0,
                97.0,
            ),
            1,
        )

        observed_at = datetime(rec_date.year, rec_date.month, rec_date.day, 18, 15, 0, tzinfo=timezone.utc)
        existing = db.execute(
            select(BehavioralTelemetryRecord).where(
                BehavioralTelemetryRecord.user_id == user.id,
                BehavioralTelemetryRecord.record_date == rec_date,
            )
        ).scalar_one_or_none()

        payload_fields = {
            "observed_at": observed_at,
            "record_date": rec_date,
            "sleep_hours": sleep_hours,
            "sleep_quality": sleep_quality,
            "focus_duration_hours": focus_hours,
            "screen_time_hours": screen_time,
            "tasks_planned": tasks_planned,
            "tasks_completed": tasks_completed,
            "task_difficulty_avg": round(3.0 + (0.4 if not is_weekend else -0.4), 1),
            "work_session_duration_hours": work_session,
            "inactivity_duration_hours": inactivity_hours,
            "interruption_count": interruption_count,
            "mood_score": mood_score,
            "perceived_stress": perceived_stress,
            "productivity_score": productivity_score,
            "data_source": "synthetic_demo",
            "energy_level": energy_level,
            "stress_level_10": stress_level_10,
            "mood_label": mood_label,
            "breaks_count": breaks_count,
            "distractions": distraction,
            "notes": note,
        }

        if existing is not None:
            if existing.data_source == "user_reported":
                skipped_user_reported += 1
                continue
            for k, v in payload_fields.items():
                setattr(existing, k, v)
            existing.updated_at = now
            updated_count += 1
        else:
            db.add(
                BehavioralTelemetryRecord(
                    id=f"tel_{uuid.uuid4().hex[:16]}",
                    user_id=user.id,
                    event_id=f"synth_demo_{user.id}_{rec_date.isoformat()}",
                    created_at=now,
                    updated_at=now,
                    **payload_fields,
                )
            )
            created_count += 1

    db.commit()
    return {
        "created": created_count,
        "updated": updated_count,
        "skipped_user_reported": skipped_user_reported,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed 30-day synthetic sample data for a target user.")
    parser.add_argument("--email", default="naumans528@gmail.com")
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args()

    with Session(get_engine()) as db:
        summary = seed_user_sample_data(db=db, email=args.email, days=args.days, seed=args.seed)
        print(f"Sample data seeding finished for {args.email}: {summary}")


if __name__ == "__main__":
    main()
