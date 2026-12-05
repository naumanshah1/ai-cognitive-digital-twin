"""Safe user-facing conversational AI ('Ask Your Twin') endpoint backed by LangGraph & Gemini."""

from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Literal, Optional, Tuple
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.api.dependencies import AuthenticatedPrincipal, check_rate_limit, get_current_user
from app.api.schemas.agent import AgentRunRequest, AgentRunResponse
from app.api.schemas.twin import (
    TwinAskRequest,
    TwinAskResponse,
    TwinConversationItem,
    TwinConversationListResponse,
    TwinPracticalStep,
    TwinSimulationPreview,
)
from app.db.models.history import AgentExecutionRecord
from app.db.models.user import User
from app.db.session import get_db
from app.ml.feature_aliases import humanize_user_facing_text
from app.services.agent_service import agent_service
from app.services.telemetry_service import TelemetryService

router = APIRouter(prefix="/api/v1/twin", tags=["Ask Your Twin"])

_NON_CLINICAL_NOTE = (
    "Cognitive Twin offers personal productivity reflections grounded strictly in your logged entries. "
    "Insights and estimates are informational only and are not medical, psychological, or causal guarantees."
)


def _format_provenance_meta(
    user_cnt: int,
    synth_cnt: int,
    raw_provenance: Optional[str],
) -> Tuple[Literal["user_reported", "synthetic_demo", "mixed", "unknown"], str, str]:
    """Build clear everyday provenance metadata separating personal check-ins, sample data & models."""
    norm = (raw_provenance or "").lower()
    if user_cnt > 0 and synth_cnt > 0:
        return (
            "mixed",
            "Your check-ins + Sample data",
            (
                f"Grounded in {user_cnt} personal check-in(s) and {synth_cnt} sample day(s). "
                "Any predictive estimates evaluate global cohort models over these entries rather than training separate per-user models."
            ),
        )
    if user_cnt > 0 and synth_cnt == 0:
        return (
            "user_reported",
            "Your personal check-ins",
            (
                f"Grounded strictly in {user_cnt} personal daily check-in(s). "
                "Model estimates apply shared baseline models rather than retraining on your entries."
            ),
        )
    if synth_cnt > 0 or "synthetic" in norm:
        return (
            "synthetic_demo",
            "Sample data",
            (
                f"Based on {synth_cnt} sample demonstration day(s) in your workspace. "
                "Add personal check-ins or remove sample data in Settings whenever you prefer."
            ),
        )
    if "real_user" in norm:
        return (
            "user_reported",
            "Your personal check-ins",
            "Grounded strictly in your logged check-ins.",
        )
    return (
        "unknown",
        "No entries logged yet",
        "Your personal insights will appear as you log your daily activity. Start with your first daily check-in.",
    )


def _scrub_internal_jargon(text: str, user_id: str) -> str:
    """Keep factual numbers intact while converting internal identifiers to natural language."""
    cleaned = text.replace(user_id, "your account")
    cleaned = re.sub(r"\(user\s+your account\)", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\buser\s+your account\b", "your account", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bexecuted tool\(s\)\b", "analysed records", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\[Verification Notice:[^\]]*\]", "", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.replace(
        "Summary revised to exclude ungrounded claims; refer to verified findings below.",
        "Here are the verified highlights observed directly in your logged entries:",
    )
    cleaned = humanize_user_facing_text(cleaned)
    return cleaned.strip()


def _resolve_response_mode(resp: AgentRunResponse) -> Tuple[Literal["ai", "fallback", "insufficient_data", "clarification"], Optional[str]]:
    ver_status = str((resp.verification or {}).get("verification_status", "")).lower()
    exec_mode = (resp.execution_mode or "").lower()
    provider = (resp.provider or "").lower()

    if ver_status == "insufficient_evidence" or (resp.data_source == "unknown" and not resp.findings):
        return (
            "insufficient_data",
            None,
        )
    if ver_status == "non_analytical_clarification":
        return ("clarification", None)
    if "fallback" in exec_mode or "fallback" in provider or provider == "mock":
        return (
            "fallback",
            "Live AI wording is temporarily offline, so your Twin summarized your logged records directly using built-in rules.",
        )
    return ("ai", None)


@router.post(
    "/ask",
    response_model=TwinAskResponse,
    dependencies=[Depends(check_rate_limit)],
    summary="Ask your personal Cognitive Twin a natural-language question",
    description="Executes the verified LangGraph + Gemini workflow strictly over the caller's own records without exposing internal traces or admin data.",
)
def ask_your_twin(
    payload: TwinAskRequest,
    current_user: AuthenticatedPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TwinAskResponse:
    db_user = db.get(User, current_user.user_id)
    if db_user is None or not db_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Active registered account required.",
        )

    user_cnt, synth_cnt = TelemetryService.get_user_source_counts(db, current_user.user_id)
    clean_question = payload.question.strip()

    constraints: List[str] = [
        "Respond directly to the user in calm, everyday language without clinical or diagnostic labels.",
        "Explicitly distinguish user-reported observations, sample data, derived insights, and hypothetical simulations.",
        "Do not claim predictive models were individually trained on this user's telemetry.",
    ]
    if payload.conversation_history:
        recent_ctx = " | ".join(
            f"{m.role}: {m.content.strip()[:180]}" for m in payload.conversation_history[-4:]
        )
        constraints.append(f"Recent conversation context: {recent_ctx}")

    agent_req = AgentRunRequest(
        goal=clean_question,
        target_user_id=None,
        simulation_params=payload.simulation_params,
        constraints=constraints,
    )
    agent_resp = agent_service.run_agent_request(
        payload=agent_req,
        principal=current_user,
        db=db,
    )

    resp_mode, fallback_notice = _resolve_response_mode(agent_resp)
    prov_code, prov_label, prov_note = _format_provenance_meta(
        user_cnt=user_cnt,
        synth_cnt=synth_cnt,
        raw_provenance=agent_resp.data_source,
    )

    answer_text = _scrub_internal_jargon(agent_resp.summary or "", current_user.user_id)
    if resp_mode == "insufficient_data" and (user_cnt + synth_cnt) == 0:
        answer_text = (
            "Your personal insights will appear as you log your daily activity. "
            "Start with your first daily check-in, and your Twin will connect your sleep, focus, and energy patterns as your history grows."
        )

    highlights = [
        _scrub_internal_jargon(str(item), current_user.user_id)
        for item in (agent_resp.findings or [])
        if str(item).strip()
    ][:5]

    if resp_mode != "insufficient_data" and len(answer_text.strip()) < 35 and highlights:
        joined = " ".join(highlights[:3]).strip()
        answer_text = f"Based on your recorded activity: {joined}"

    practical_steps: List[TwinPracticalStep] = []
    for rec in (agent_resp.recommendations or [])[:3]:
        if not isinstance(rec, dict):
            continue
        title = str(rec.get("title") or "").strip()
        action = str(rec.get("proposed_action") or rec.get("action") or "").strip()
        if title and action:
            reason_txt = str(rec.get("rationale") or rec.get("explanation") or "")[:240]
            practical_steps.append(
                TwinPracticalStep(
                    title=_scrub_internal_jargon(title, current_user.user_id),
                    action=_scrub_internal_jargon(action, current_user.user_id),
                    reason=_scrub_internal_jargon(reason_txt, current_user.user_id) if reason_txt else None,
                )
            )

    sim_preview: Optional[TwinSimulationPreview] = None
    if isinstance(agent_resp.simulation_result, dict):
        b_val = agent_resp.simulation_result.get("baseline_prediction")
        s_val = agent_resp.simulation_result.get("simulated_prediction")
        d_val = agent_resp.simulation_result.get("prediction_delta")
        sim_preview = TwinSimulationPreview(
            baseline_score=round(float(b_val), 1) if isinstance(b_val, (int, float)) else None,
            projected_score=round(float(s_val), 1) if isinstance(s_val, (int, float)) else None,
            delta_points=round(float(d_val), 1) if isinstance(d_val, (int, float)) else None,
            disclaimer="Hypothetical model calculation — explores possible direction under model assumptions, not causal proof.",
        )

    return TwinAskResponse(
        request_id=agent_resp.request_id,
        question=clean_question,
        answer=answer_text,
        highlights=highlights,
        practical_next_steps=practical_steps,
        simulation_preview=sim_preview,
        response_mode=resp_mode,
        fallback_notice=fallback_notice,
        data_provenance=prov_code,
        provenance_label=prov_label,
        provenance_note=prov_note,
        non_clinical_note=_NON_CLINICAL_NOTE,
        created_at=datetime.now(timezone.utc),
    )


@router.get(
    "/conversations",
    response_model=TwinConversationListResponse,
    summary="List recent Ask Your Twin conversation turns for caller",
    description="Returns sanitized recent Ask Your Twin exchanges strictly owned by the authenticated caller.",
)
def list_my_twin_conversations(
    limit: int = Query(15, ge=1, le=50),
    current_user: AuthenticatedPrincipal = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TwinConversationListResponse:
    rows = list(
        db.scalars(
            select(AgentExecutionRecord)
            .where(AgentExecutionRecord.user_id == current_user.user_id)
            .order_by(desc(AgentExecutionRecord.created_at))
            .limit(limit)
        ).all()
    )
    items: List[TwinConversationItem] = []
    for row in rows:
        ver_details: Dict[str, Any] = row.verification_details if isinstance(row.verification_details, dict) else {}
        ver_status = str(ver_details.get("verification_status", "")).lower()
        mode: Literal["ai", "fallback", "insufficient_data", "clarification"]
        if ver_status == "insufficient_evidence":
            mode = "insufficient_data"
        elif ver_status == "non_analytical_clarification":
            mode = "clarification"
        elif row.fallback_used or (row.provider or "").lower() in ("deterministic_fallback", "mock"):
            mode = "fallback"
        else:
            mode = "ai"

        items.append(
            TwinConversationItem(
                request_id=row.request_id,
                question=row.user_goal,
                answer=_scrub_internal_jargon(row.findings_summary or "", current_user.user_id),
                highlights=[
                    _scrub_internal_jargon(str(f), current_user.user_id)
                    for f in (row.findings or [])
                    if str(f).strip()
                ][:4],
                response_mode=mode,
                data_provenance=row.data_source or "unknown",
                created_at=row.created_at,
            )
        )
    return TwinConversationListResponse(items=items)
