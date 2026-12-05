"""Canonical simulation feature alias normalization and human-friendly language mapping."""

from __future__ import annotations

import re
from typing import Any, Dict

SIMULATION_FEATURE_ALIASES: Dict[str, str] = {
    "sleep duration": "sleep_hours",
    "hours of sleep": "sleep_hours",
    "sleep hours": "sleep_hours",
    "sleep time": "sleep_hours",
    "nightly sleep": "sleep_hours",
    "sleep": "sleep_hours",
    "sleep quality": "sleep_quality",
    "deep focus": "focus_duration_hours",
    "deep focus time": "focus_duration_hours",
    "deep focus hours": "focus_duration_hours",
    "focus hours": "focus_duration_hours",
    "focus duration": "focus_duration_hours",
    "focus duration hours": "focus_duration_hours",
    "focus time": "focus_duration_hours",
    "screen time": "screen_time_hours",
    "screen time hours": "screen_time_hours",
    "daily screen time": "screen_time_hours",
    "work session length": "work_session_duration_hours",
    "work session duration": "work_session_duration_hours",
    "work session duration hours": "work_session_duration_hours",
    "workday length": "work_session_duration_hours",
    "inactive time": "inactivity_duration_hours",
    "inactivity time": "inactivity_duration_hours",
    "inactivity duration": "inactivity_duration_hours",
    "inactivity duration hours": "inactivity_duration_hours",
    "break time": "inactivity_duration_hours",
    "rest time": "inactivity_duration_hours",
    "interruptions": "interruption_count",
    "interruption count": "interruption_count",
    "daily interruptions": "interruption_count",
    "stress level": "perceived_stress",
    "stress": "perceived_stress",
    "perceived stress": "perceived_stress",
    "mood": "mood_score",
    "mood score": "mood_score",
    "tasks planned": "tasks_planned",
    "tasks completed": "tasks_completed",
    "task difficulty": "task_difficulty_avg",
    "task difficulty avg": "task_difficulty_avg",
    "energy level": "energy_level",
}

HUMAN_FEATURE_LABELS: Dict[str, str] = {
    "focus_duration_hours": "Deep focus time",
    "sleep_hours": "Sleep duration",
    "sleep_quality": "Sleep quality",
    "screen_time_hours": "Screen time",
    "work_session_duration_hours": "Work session length",
    "inactivity_duration_hours": "Inactive time",
    "perceived_stress": "Stress level",
    "mood_score": "Mood",
    "energy_level": "Energy level",
    "interruption_count": "Daily interruptions",
    "tasks_planned": "Tasks planned",
    "tasks_completed": "Tasks completed",
    "task_completion_rate": "Task completion rate",
    "task_difficulty_avg": "Average task difficulty",
    "work_session_utilization": "Focus share of work session",
    "inactivity_ratio": "Break share of work session",
}

DRIFT_STATUS_HUMAN_LABELS: Dict[str, str] = {
    "strong_drift": "Noticeable change in your recent routine",
    "moderate_drift": "Moderate change in your recent routine",
    "tentative_drift": "Early shift in your recent routine",
    "no_drift": "Steady recent routine",
}


def normalize_simulation_feature_name(raw_name: str) -> str:
    """Map natural-language phrases and formatted variants to canonical feature names."""
    if not isinstance(raw_name, str):
        return raw_name
    cleaned = re.sub(r"[\s_\-]+", " ", raw_name.strip().lower())
    if cleaned in SIMULATION_FEATURE_ALIASES:
        return SIMULATION_FEATURE_ALIASES[cleaned]
    underscore_candidate = cleaned.replace(" ", "_")
    if underscore_candidate in HUMAN_FEATURE_LABELS:
        return underscore_candidate
    return raw_name.strip()


def normalize_simulation_modifications(modifications: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize a dictionary of scenario modifications to canonical feature keys."""
    if not isinstance(modifications, dict):
        return modifications
    normalized: Dict[str, Any] = {}
    for raw_key, val in modifications.items():
        canon_key = normalize_simulation_feature_name(raw_key) if isinstance(raw_key, str) else raw_key
        normalized[canon_key] = val
    return normalized


def humanize_feature_name(feat_name: str) -> str:
    """Return an everyday product label for a canonical feature identifier."""
    norm = normalize_simulation_feature_name(feat_name) if isinstance(feat_name, str) else str(feat_name)
    if norm in HUMAN_FEATURE_LABELS:
        return HUMAN_FEATURE_LABELS[norm]
    return re.sub(r"_+", " ", str(feat_name)).strip().capitalize()


def humanize_user_facing_text(text: str) -> str:
    """Replace internal field identifiers, drift enum tokens, and stiff technical phrasing."""
    if not text:
        return ""
    out = text

    # Drift states (quoted or bare)
    for raw_state, friendly in DRIFT_STATUS_HUMAN_LABELS.items():
        out = re.sub(
            rf"['\"]?\b{re.escape(raw_state)}\b['\"]?",
            friendly,
            out,
            flags=re.IGNORECASE,
        )

    # Canonical feature keys (quoted or bare) -> everyday labels
    for raw_feat, friendly in sorted(HUMAN_FEATURE_LABELS.items(), key=lambda kv: -len(kv[0])):
        out = re.sub(
            rf"['\"]?\b{re.escape(raw_feat)}\b['\"]?",
            friendly,
            out,
        )

    # Provenance & scope cleanup for conversational UI
    replacements = [
        ("mixed recorded user telemetry and synthetic demo telemetry", "your personal check-ins and sample activity"),
        ("recorded user telemetry and synthetic demo telemetry", "your personal check-ins and sample activity"),
        ("synthetic demo telemetry", "sample activity"),
        ("recorded user telemetry", "your personal check-ins"),
        ("real_user_telemetry", "your personal check-ins"),
        ("synthetic_demo_telemetry", "sample activity"),
        ("user_observations_and_global_model", "your logged entries and shared baseline models"),
        ("user_observations_only", "your own logged entries"),
        ("not_applicable", "shared baseline models (not retrained per user)"),
        ("behavioral drift assessment", "recent routine comparison"),
        ("drift assessment", "recent routine comparison"),
        ("flagged features:", "shifted areas:"),
        ("flagged feature(s):", "shifted area(s):"),
        ("Average Sleep duration", "Average sleep duration"),
        ("Average Deep focus time", "Average deep focus time"),
        ("Average Screen time", "Average screen time"),
    ]
    for src, dst in replacements:
        out = re.sub(re.escape(src), dst, out, flags=re.IGNORECASE)

    out = re.sub(r"\s{2,}", " ", out)
    return out.strip()
