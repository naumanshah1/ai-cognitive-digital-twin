"""Regression tests for Milestone 2.3.3: Evidence Verification Lifecycle & Truthful Responses."""

import json
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.agent import CognitiveTwinAgent
from app.agent.executor import ToolExecutor
from app.agent.models import (
    AgentMode,
    AgentPlan,
    AgentRequest,
    AgentResponse,
    ExecutionStatus,
    ToolCallProposal,
    ToolExecutionResult,
    ToolExecutionStatus,
    VerificationStatus,
)
from app.agent.providers import BaseLLMProvider, MockLLMProvider
from app.agent.providers.gemini import GeminiProvider
from app.agent.tools import ToolExecutionContext
from app.agent.verification import EvidenceVerifier
from app.api.dependencies import login_rate_limiter, rate_limiter
from app.api.schemas.agent import AgentRunRequest
from app.core.config import get_settings
from app.core.security import hash_password
from app.db.base import Base
from app.db.models.history import AgentExecutionRecord
from app.db.models.user import User
from app.db.session import create_app_engine, reset_engine, set_engine
from app.main import app
from app.services.agent_service import agent_service

client = TestClient(app, raise_server_exceptions=False)


class _ScriptedSynthesisProvider(BaseLLMProvider):
    """Test provider allowing scripted plans and synthesized summaries/findings."""

    model_id = "scripted-test"

    def __init__(self, summary: str, findings: list[str] | None = None, tools: list[ToolCallProposal] | None = None):
        self._summary = summary
        self._findings = findings
        self._tools = tools

    def generate_plan(self, request, available_tools, iteration=0, prior_results=None) -> AgentPlan:
        if prior_results:
            return AgentPlan(intent="completed", rationale="Done.", planned_tools=[])
        if self._tools is not None:
            return AgentPlan(intent="scripted", rationale="Scripted tools", planned_tools=self._tools)
        return AgentPlan(
            intent="behavioral_summary",
            rationale="Default summary",
            planned_tools=[
                ToolCallProposal(
                    tool_name="get_behavioral_summary",
                    arguments={"user_id": request.user_id, "days": 7},
                    reason="Fetch summary",
                    expected_output="Summary",
                )
            ],
        )

    def synthesize_findings(self, request, tool_results):
        return {
            "summary": self._summary,
            "findings": (
                self._findings
                if self._findings is not None
                else [r.evidence_summary for r in tool_results if r.evidence_summary]
            ),
        }


class _FailingSynthesisProvider(MockLLMProvider):
    def synthesize_findings(self, request, tool_results):
        raise RuntimeError("Simulated provider synthesis outage")


@pytest.fixture(autouse=True)
def isolated_verif_env(monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("ALLOW_DEV_TOKENS", "true")
    monkeypatch.setenv("API_AUTH_SECRET", "dev-secret-key-change-in-production")
    get_settings.cache_clear()

    engine = create_app_engine("sqlite:///:memory:")
    set_engine(engine)
    Base.metadata.create_all(engine)
    rate_limiter.history.clear()
    login_rate_limiter.history.clear()

    with Session(engine) as s:
        s.add(
            User(
                id="usr_verif_01",
                username="verif_user",
                display_name="Verif User",
                email="verif@example.com",
                hashed_password=hash_password("VerifPass123!"),
                role="user",
                is_active=True,
                token_version=1,
            )
        )
        s.commit()

    ctx = ToolExecutionContext.get_instance()
    ctx.clear_user_telemetry()
    agent_service._agent = CognitiveTwinAgent(provider=MockLLMProvider())

    yield engine

    ctx.clear_user_telemetry()
    agent_service._agent = None
    reset_engine()
    get_settings.cache_clear()


# ---------------------------------------------------------------------------
# 1. ToolExecutor Status Classification Tests (separate from Agent Verification)
# ---------------------------------------------------------------------------


def test_tool_executor_classifies_success_insufficient_error_and_rejected():
    executor = ToolExecutor()

    # Successful analytical execution on synthetic demo user
    res_ok = executor.execute(
        ToolCallProposal(
            tool_name="get_behavioral_summary",
            arguments={"user_id": "synthetic_0001", "days": 7},
            reason="Summary",
            expected_output="Averages",
        ),
        authorized_user="synthetic_0001",
        allow_demo_mode=True,
    )
    assert res_ok.status == ToolExecutionStatus.SUCCESS
    assert res_ok.error_message is None
    assert res_ok.data["records_analyzed"] == 7

    # Insufficient data is NOT classified as SUCCESS, and original diagnostic payload is preserved
    res_insuff = executor.execute(
        ToolCallProposal(
            tool_name="get_behavioral_summary",
            arguments={"user_id": "usr_verif_01", "days": 7},
            reason="Summary",
            expected_output="Averages",
        ),
        authorized_user="usr_verif_01",
        allow_demo_mode=False,
    )
    assert res_insuff.status == ToolExecutionStatus.INSUFFICIENT_DATA
    assert res_insuff.data is not None
    assert res_insuff.data["insufficient_data"] is True
    assert res_insuff.data["error_code"] == "INSUFFICIENT_DATA"
    assert res_insuff.error_message is not None

    # In-payload tool error (impossible simulation value) -> ERROR, preserving structured payload
    res_err = executor.execute(
        ToolCallProposal(
            tool_name="run_what_if_simulation",
            arguments={
                "user_id": "synthetic_0001",
                "modifications": {"focus_duration_hours": 35.0},
                "task_type": "retrospective",
            },
            reason="Invalid sim",
            expected_output="Delta",
        ),
        authorized_user="synthetic_0001",
        allow_demo_mode=True,
    )
    assert res_err.status == ToolExecutionStatus.ERROR
    assert res_err.data is not None and "error" in res_err.data
    assert "35" in res_err.error_message or "maximum" in res_err.error_message

    # Demo disabled policy return -> REJECTED
    res_rej = executor.execute(
        ToolCallProposal(
            tool_name="get_behavioral_summary",
            arguments={"user_id": "synthetic_0001", "days": 7},
            reason="Demo rejected",
            expected_output="Error",
        ),
        authorized_user="synthetic_0001",
        allow_demo_mode=False,
    )
    assert res_rej.status == ToolExecutionStatus.REJECTED
    assert res_rej.data is not None and res_rej.data["error_code"] == "DEMO_MODE_DISABLED"


# ---------------------------------------------------------------------------
# 2. Lifecycle Ordering, Grounded Verification & Sanitization
# ---------------------------------------------------------------------------


def test_verification_runs_after_synthesis_and_sanitizes_unsupported_claims(isolated_verif_env):
    # Provider injects one supported sentence + one hallucinated metric sentence (999.5) + unsafe clinical finding
    provider = _ScriptedSynthesisProvider(
        summary="Telemetry summary completed for user synthetic_0001. Your score surged by 999.5 points overnight.",
        findings=[
            "Analyzed 7 days for user synthetic_0001.",
            "User shows signs of clinical burnout with 888.4 stress units.",
        ],
    )
    agent = CognitiveTwinAgent(provider=provider)

    with patch.object(agent.verifier, "verify", wraps=agent.verifier.verify) as spy_verify:
        resp = agent.run(
            AgentRequest(
                request_id="v-post-synth",
                query="Summarize telemetry",
                user_id="synthetic_0001",
            ),
            allow_demo_mode=True,
        )

    # Verifier actually inspected the synthesized summary rather than placeholder text
    assert spy_verify.call_count == 1
    assert "999.5" in spy_verify.call_args.kwargs["summary"]

    # Trace ordering places synthesize_response strictly before verify_results before generate_final_response
    steps = [s["step"] for s in resp.execution_trace]
    assert steps.index("execute_tools") < steps.index("synthesize_response")
    assert steps.index("synthesize_response") < steps.index("verify_results")
    assert steps.index("verify_results") < steps.index("generate_final_response")

    assert resp.verification is not None
    assert resp.verification.is_verified is False
    assert resp.verification.analytical_verification is False
    assert any("999.5" in c for c in resp.verification.unsupported_claims)

    # Sanitized response removes hallucinated claim while keeping supported sentence and findings
    assert "999.5" not in resp.summary
    assert "Telemetry summary completed for user synthetic_0001." in resp.summary
    assert "Verification Notice" in resp.summary
    assert "Analyzed 7 days for user synthetic_0001." in resp.findings
    assert all("888.4" not in f and "burnout" not in f.lower() for f in resp.findings)


def test_supported_claims_remain_verified():
    agent = CognitiveTwinAgent(provider=MockLLMProvider())
    resp = agent.run(
        AgentRequest(
            request_id="v-ok",
            query="Summarize behavioral patterns for synthetic_0001",
            user_id="synthetic_0001",
        ),
        allow_demo_mode=True,
    )
    assert resp.status == ExecutionStatus.COMPLETED
    assert resp.verification is not None
    assert resp.verification.is_verified is True
    assert resp.verification.verification_status == VerificationStatus.VERIFIED
    assert resp.verification.analytical_verification is True
    assert resp.verification.unsupported_claims == []


# ---------------------------------------------------------------------------
# 3. Failure, Insufficient Data, Mixed Partial, Rejection & Clarification States
# ---------------------------------------------------------------------------


def test_all_tools_failing_produces_is_verified_false():
    provider = _ScriptedSynthesisProvider(
        summary="Completed analysis.",
        tools=[
            ToolCallProposal(
                tool_name="run_what_if_simulation",
                arguments={
                    "user_id": "synthetic_0001",
                    "modifications": {"focus_duration_hours": 35.0},
                    "task_type": "retrospective",
                },
                reason="Invalid focus simulation",
                expected_output="Delta",
            )
        ],
    )
    agent = CognitiveTwinAgent(provider=provider)
    resp = agent.run(
        AgentRequest(request_id="v-fail", query="Simulate focus 35h", user_id="synthetic_0001"),
        allow_demo_mode=True,
    )
    assert resp.status == ExecutionStatus.PARTIAL
    assert resp.simulation_results is None
    assert resp.verification is not None
    assert resp.verification.is_verified is False
    assert resp.verification.verification_status == VerificationStatus.UNVERIFIED
    assert resp.verification.analytical_verification is False


def test_all_tools_insufficient_data_produces_is_verified_false(isolated_verif_env):
    agent = CognitiveTwinAgent(provider=MockLLMProvider())
    with Session(isolated_verif_env) as session:
        resp = agent.run(
            AgentRequest(
                request_id="v-insuff",
                query="Summarize my behavioral metrics",
                user_id="usr_verif_01",
            ),
            db=session,
            allow_demo_mode=False,
        )
    assert resp.status == ExecutionStatus.PARTIAL
    assert resp.verification is not None
    assert resp.verification.is_verified is False
    assert resp.verification.verification_status == VerificationStatus.INSUFFICIENT_EVIDENCE
    assert resp.verification.analytical_verification is False
    assert len(resp.verification.missing_evidence) >= 1


def test_mixed_success_and_failure_produces_truthful_partial_status():
    provider = _ScriptedSynthesisProvider(
        summary="Partial analysis generated from tools.",
        tools=[
            ToolCallProposal(
                tool_name="get_behavioral_summary",
                arguments={"user_id": "synthetic_0001", "days": 7},
                reason="Valid summary",
                expected_output="Averages",
            ),
            ToolCallProposal(
                tool_name="run_what_if_simulation",
                arguments={
                    "user_id": "synthetic_0001",
                    "modifications": {"focus_duration_hours": 35.0},
                    "task_type": "retrospective",
                },
                reason="Invalid sim",
                expected_output="Delta",
            ),
        ],
    )
    agent = CognitiveTwinAgent(provider=provider)
    resp = agent.run(
        AgentRequest(request_id="v-mixed", query="Summary and invalid sim", user_id="synthetic_0001"),
        allow_demo_mode=True,
    )
    assert resp.status == ExecutionStatus.PARTIAL
    assert resp.verification is not None
    assert resp.verification.is_verified is False
    assert resp.verification.verification_status == VerificationStatus.PARTIALLY_VERIFIED
    assert resp.verification.analytical_verification is False
    assert any("Analyzed 7 days" in f for f in resp.findings)
    assert any("failed during execution" in l for l in resp.limitations_and_uncertainty)


def test_policy_rejection_and_clarification_truthful_verification(isolated_verif_env):
    # A. Tool-level policy rejection
    agent_unk = CognitiveTwinAgent(provider=MockLLMProvider(behavior="unknown_tool"))
    resp_rej = agent_unk.run(
        AgentRequest(request_id="v-rej-tool", query="Run shell", user_id="synthetic_0001"),
        allow_demo_mode=True,
    )
    assert resp_rej.status == ExecutionStatus.PARTIAL
    assert resp_rej.verification is not None
    assert resp_rej.verification.is_verified is False
    assert resp_rej.verification.verification_status == VerificationStatus.REJECTED
    assert resp_rej.verification.analytical_verification is False

    # B. Early validation rejection (deleted/unknown DB user)
    with Session(isolated_verif_env) as session:
        resp_early = CognitiveTwinAgent(mode="mock").run(
            AgentRequest(request_id="v-rej-early", query="Summarize telemetry", user_id="usr_missing_x"),
            db=session,
            allow_demo_mode=False,
        )
    assert resp_early.status == ExecutionStatus.REJECTED
    assert resp_early.verification is not None
    assert resp_early.verification.is_verified is False
    assert resp_early.verification.verification_status == VerificationStatus.REJECTED
    assert resp_early.verification.analytical_verification is False

    # C. Clarification-only response -> explicit NON_ANALYTICAL, analytical_verification=False, is_verified=False
    resp_clar = CognitiveTwinAgent(mode="mock").run(
        AgentRequest(request_id="v-clar", query="What is the weather tomorrow?", user_id="synthetic_0001"),
        allow_demo_mode=True,
    )
    assert resp_clar.status == ExecutionStatus.PARTIAL
    assert resp_clar.verification is not None
    assert resp_clar.verification.verification_status == VerificationStatus.NON_ANALYTICAL
    assert resp_clar.verification.is_verified is False
    assert resp_clar.verification.analytical_verification is False


def test_no_tools_executed_and_synthesis_failure_never_verified():
    # Planner produces 0 tools -> UNVERIFIED
    provider_empty = _ScriptedSynthesisProvider(summary="Everything looks great at 88.5 points!", tools=[])
    resp_empty = CognitiveTwinAgent(provider=provider_empty).run(
        AgentRequest(request_id="v-notools", query="Do something", user_id="synthetic_0001"),
        allow_demo_mode=True,
    )
    assert resp_empty.verification is not None
    assert resp_empty.verification.is_verified is False
    assert resp_empty.verification.verification_status == VerificationStatus.UNVERIFIED

    # Provider synthesis fails while tool also failed -> fallback summary, still UNVERIFIED
    provider_fail_synth = _FailingSynthesisProvider()
    resp_fail = CognitiveTwinAgent(provider=provider_fail_synth).run(
        AgentRequest(
            request_id="v-synth-fail",
            query="Simulate focus",
            user_id="synthetic_0001",
            simulation_params={"focus_duration_hours": 35.0},
        ),
        allow_demo_mode=True,
    )
    assert resp_fail.verification is not None
    assert resp_fail.verification.is_verified is False
    assert any("Provider synthesis failed" in l for l in resp_fail.limitations_and_uncertainty)


# ---------------------------------------------------------------------------
# 4. AgentService Defaults, History Agreement, & API Response Sanitization
# ---------------------------------------------------------------------------


def test_agent_service_missing_verification_defaults_false_and_history_agrees(isolated_verif_env):
    engine = isolated_verif_env

    # A. Direct AgentService test when agent returns verification=None -> MUST default to is_verified=False
    fake_resp = AgentResponse(
        request_id="req_no_verif",
        query="Summarize behavior",
        status=ExecutionStatus.COMPLETED,
        summary="Summary without verifier output.",
        findings=[],
        provider_mode="mock:mock",
        verification=None,
    )
    principal = SimpleNamespace(
        user_id="usr_verif_01",
        is_authorized_for_user=lambda uid: uid == "usr_verif_01",
    )
    with Session(engine) as session:
        with patch.object(agent_service, "get_agent") as mock_get_agent:
            mock_get_agent.return_value.run.return_value = fake_resp
            api_res = agent_service.run_agent_request(
                AgentRunRequest(goal="Summarize behavior", request_id="req_no_verif"),
                principal=principal,
                db=session,
            )
        assert api_res.verification["is_verified"] is False
        assert api_res.verification["verification_status"] == "unverified"
        assert api_res.verification["analytical_verification"] is False
        db_rec = session.scalar(
            select(AgentExecutionRecord).where(AgentExecutionRecord.request_id == "req_no_verif")
        )
        assert db_rec is not None
        assert db_rec.verification_passed is False

    # B. End-to-end API route with hallucinating provider persists sanitized summary + verification_passed=False
    hallucinating_provider = _ScriptedSynthesisProvider(
        summary="Telemetry verified for synthetic_user_00. Productivity reached 777.7 points.",
        findings=["Analyzed 14 days for user synthetic_0001.", "False spike of 666.6 detected."],
    )
    agent_service._agent = CognitiveTwinAgent(provider=hallucinating_provider)

    api_hall = client.post(
        "/api/v1/agent/run",
        headers={"Authorization": "Bearer dev-synthetic-00"},
        json={"goal": "Summarize my telemetry patterns"},
    )
    assert api_hall.status_code == 200
    body = api_hall.json()
    assert "777.7" not in body["summary"]
    assert "666.6" not in " ".join(body["findings"])
    assert body["verification"]["is_verified"] is False
    assert body["verification"]["analytical_verification"] is False

    hist = client.get(
        f"/api/v1/agent/history/{body['request_id']}",
        headers={"Authorization": "Bearer dev-synthetic-00"},
    )
    assert hist.status_code == 200
    assert hist.json()["verification_passed"] == body["verification"]["is_verified"]
    assert hist.json()["findings_summary"] == body["summary"]


# ---------------------------------------------------------------------------
# 5. Gemini vs Deterministic Provider Verification Lifecycle Parity
# ---------------------------------------------------------------------------


def test_gemini_and_deterministic_paths_share_same_verification_lifecycle():
    # A. Gemini provider (with mocked underlying ChatGoogleGenerativeAI) outputting ungrounded claim
    with patch("app.agent.providers.gemini.ChatGoogleGenerativeAI") as mock_chat_cls:
        mock_llm = mock_chat_cls.return_value
        plan_json = json.dumps(
            {
                "intent": "behavioral_summary",
                "rationale": "Summarize",
                "planned_tools": [
                    {
                        "tool_name": "get_behavioral_summary",
                        "arguments": {"user_id": "synthetic_0001", "days": 7},
                        "reason": "Summary",
                        "expected_output": "Averages",
                    }
                ],
                "requires_clarification": False,
            }
        )
        synth_json = json.dumps(
            {
                "summary": "Your focus averaged 4.0h. Your score jumped to 912.3 points!",
                "findings": ["Analyzed 7 days for user synthetic_0001."],
            }
        )
        mock_llm.invoke.side_effect = [
            SimpleNamespace(content=plan_json),
            SimpleNamespace(content=synth_json),
        ]

        gemini_provider = GeminiProvider(api_key="test-fake-key-only")
        gem_agent = CognitiveTwinAgent(provider=gemini_provider, mode=AgentMode.LLM.value)
        gem_resp = gem_agent.run(
            AgentRequest(request_id="v-gem", query="Summarize patterns", user_id="synthetic_0001"),
            allow_demo_mode=True,
        )

    assert gem_resp.verification is not None
    assert gem_resp.verification.is_verified is False
    assert any("912.3" in c for c in gem_resp.verification.unsupported_claims)
    assert "912.3" not in gem_resp.summary

    # B. Deterministic mode executing insufficient-data path passes through identical verification lifecycle
    det_agent = CognitiveTwinAgent(mode=AgentMode.DETERMINISTIC.value)
    det_resp = det_agent.run(
        AgentRequest(request_id="v-det", query="Review drift", user_id="usr_nonexistent_det"),
        allow_demo_mode=False,
    )
    assert det_resp.verification is not None
    assert det_resp.verification.is_verified is False
    assert det_resp.verification.verification_status == VerificationStatus.INSUFFICIENT_EVIDENCE
    steps = [s["step"] for s in det_resp.execution_trace]
    assert steps.index("synthesize_response") < steps.index("verify_results")
    assert steps.index("verify_results") < steps.index("generate_final_response")


# ---------------------------------------------------------------------------
# 6. Milestone 2.3.3.2 – Signed Negative Numbers, Policy History & Fallback
# ---------------------------------------------------------------------------


def test_negative_number_verification_identifiers_and_dates():
    verifier = EvidenceVerifier()
    tool_res = [
        ToolExecutionResult(
            tool_name="run_what_if_simulation",
            status=ToolExecutionStatus.SUCCESS,
            data={
                "user_id": "synthetic_0001",
                "origin_date": "2026-05-10",
                "baseline_prediction": 75.0,
                "simulated_prediction": 62.5,
                "prediction_delta": -12.5,
                "task_completion_rate": 0.823,
            },
            evidence_summary=(
                "What-if simulation (REC-DAT-001 on 2026-05-10): Baseline 75.0 -> Simulated 62.5 "
                "(Delta: -12.5 pts) with 4.5h focus."
            ),
        )
    ]

    # 1. Unsupported signed negative decimal (-25.4) MUST be flagged and sanitized
    res_neg_dec = verifier.verify(
        summary="Telemetry checked on 2026-05-10. Score changed by -25.4 points.",
        findings=["Simulation delta was -12.5 pts."],
        tool_results=tool_res,
    )
    assert res_neg_dec.is_verified is False
    assert any("-25.4" in c for c in res_neg_dec.unsupported_claims)
    assert "-25.4" not in (res_neg_dec.sanitized_response or "")
    assert "2026-05-10" in (res_neg_dec.sanitized_response or "")

    # 2. Unsupported signed negative integer (-42) MUST be flagged and sanitized
    res_neg_int = verifier.verify(
        summary="Simulation completed. Productivity dropped by -42 pts.",
        findings=["What-if baseline was 75.0 pts."],
        tool_results=tool_res,
    )
    assert res_neg_int.is_verified is False
    assert any("-42" in c for c in res_neg_int.unsupported_claims)
    assert "-42" not in (res_neg_int.sanitized_response or "")

    # 3. Supported negative value (-12.5), positive decimal/unit (4.5h), IDs (REC-DAT-001), & dates (2026-05-10) verify cleanly
    res_ok = verifier.verify(
        summary=(
            "Under model REC-DAT-001 as of 2026-05-10, hypothetical focus 4.5h yields -12.5 pts delta "
            "from 75.0 to 62.5 (non-causal counterfactual)."
        ),
        findings=["Baseline 75.0 -> Simulated 62.5 (-12.5 pts)."],
        tool_results=tool_res,
    )
    assert res_ok.is_verified is True
    assert res_ok.unsupported_claims == []

    # 4. Unsupported unit-suffixed positive decimal (999.5h) still flagged cleanly
    res_unit = verifier.verify(
        summary="Focus reached 999.5h on 2026-05-10 (hypothetical).",
        findings=[],
        tool_results=tool_res,
    )
    assert res_unit.is_verified is False
    assert any("999.5" in c for c in res_unit.unsupported_claims)


def test_policy_rejected_tool_recorded_truthfully_in_persisted_history(isolated_verif_env):
    engine = isolated_verif_env
    agent_service._agent = CognitiveTwinAgent(provider=MockLLMProvider(behavior="unknown_tool"))

    res = client.post(
        "/api/v1/agent/run",
        headers={"Authorization": "Bearer dev-synthetic-00"},
        json={"goal": "Run system diagnostics"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "PARTIAL"
    assert body["verification"]["is_verified"] is False
    assert body["verification"]["verification_status"] == "rejected"

    req_id = body["request_id"]
    hist = client.get(
        f"/api/v1/agent/history/{req_id}",
        headers={"Authorization": "Bearer dev-synthetic-00"},
    )
    assert hist.status_code == 200
    hist_data = hist.json()
    assert hist_data["verification_passed"] is False
    assert len(hist_data["tools_called"]) == 1
    entry = hist_data["tools_called"][0]
    assert entry["tool_name"] == "unauthorized_system_shell"
    assert entry["status"] == "REJECTED"
    assert entry["executed"] is False

    # Verify DB record directly
    with Session(engine) as session:
        rec = session.scalar(
            select(AgentExecutionRecord).where(AgentExecutionRecord.request_id == req_id)
        )
        assert rec is not None
        assert rec.verification_passed is False
        assert rec.tools_called[0]["status"] == "REJECTED"
        assert rec.tools_called[0]["executed"] is False


def test_gemini_internal_fallback_observable_without_false_gemini_attribution(isolated_verif_env):
    engine = isolated_verif_env

    with patch("app.agent.providers.gemini.ChatGoogleGenerativeAI") as mock_chat_cls:
        mock_llm = mock_chat_cls.return_value
        plan_json = json.dumps(
            {
                "intent": "behavioral_summary",
                "rationale": "Summarize recent patterns",
                "planned_tools": [
                    {
                        "tool_name": "get_behavioral_summary",
                        "arguments": {"user_id": "synthetic_0001", "days": 7},
                        "reason": "Retrieve behavioral summary",
                        "expected_output": "Summary averages",
                    }
                ],
                "requires_clarification": False,
            }
        )
        # First invoke (planning) returns valid JSON; second invoke (synthesis) raises error containing secret text
        mock_llm.invoke.side_effect = [
            SimpleNamespace(content=plan_json),
            RuntimeError("Upstream HTTP failure with key AIzaSySecretKeyLeakMustNotEscape"),
        ]

        gemini_provider = GeminiProvider(api_key="test-fake-key-only")
        agent_service._agent = CognitiveTwinAgent(provider=gemini_provider, mode=AgentMode.LLM.value)

        res = client.post(
            "/api/v1/agent/run",
            headers={"Authorization": "Bearer dev-token-synthetic_0001"},
            json={"goal": "Summarize my telemetry"},
        )

    assert res.status_code == 200, res.text
    body = res.json()

    # Evidence-grounded fallback succeeds cleanly without claiming Gemini wrote it or leaking secret text
    assert body["status"] == "COMPLETED"
    assert body["verification"]["is_verified"] is True
    assert body["verification"]["verification_status"] == "verified"
    assert body["provider"] == "deterministic_fallback"
    assert body["execution_mode"] == "deterministic_fallback"
    assert "Gemini synthesis unavailable" in body["summary"]
    assert "AIzaSySecretKeyLeakMustNotEscape" not in json.dumps(body)
    assert "Gemini synthesis unavailable (RuntimeError)" in body["disclaimer"]

    synth_steps = [s for s in body["execution_trace_summary"] if s.get("step") == "synthesize_response"]
    assert len(synth_steps) == 1
    assert synth_steps[0]["used_fallback"] is True
    assert synth_steps[0]["synthesis_provider"] == "deterministic_fallback"

    with Session(engine) as session:
        rec = session.scalar(
            select(AgentExecutionRecord).where(AgentExecutionRecord.request_id == body["request_id"])
        )
        assert rec is not None
        assert rec.provider == "deterministic_fallback"
        assert rec.execution_mode == "deterministic_fallback"
        assert rec.verification_passed is True

