"""Service layer bridging FastAPI HTTP endpoints with the LangGraph CognitiveTwinAgent."""

import time
import uuid
from typing import Any, Dict, Optional
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.agent.agent import CognitiveTwinAgent
from app.agent.models import (
    AgentRequest,
    AgentResponse,
    ExecutionStatus,
    normalize_data_provenance,
    normalize_personalization_scope,
    normalize_training_provenance,
)
from app.agent.providers.factory import ProviderFactory
from app.agent.tools import is_synthetic_persona_id
from app.api.dependencies import AuthenticatedPrincipal
from app.api.schemas.agent import AgentRunRequest, AgentRunResponse
from app.core.config import get_settings
from app.db.models.user import User
from app.services.history_service import HistoryService


class AgentService:
    """Manages agent execution, authorization verification, and persistence."""

    def __init__(
        self,
        agent: Optional[CognitiveTwinAgent] = None,
    ):
        self._agent = agent

    def get_agent(self, mode: Optional[str] = None) -> CognitiveTwinAgent:
        """Returns initialized agent instance."""
        if self._agent is not None:
            return self._agent
        settings = get_settings()
        selected_mode = mode or settings.agent_mode
        provider = ProviderFactory.create_provider(mode=selected_mode)
        return CognitiveTwinAgent(
            provider=provider,
            mode=selected_mode,
            max_steps=settings.agent_max_steps,
            max_tool_calls=settings.agent_max_tool_calls,
        )

    def run_agent_request(
        self,
        payload: AgentRunRequest,
        principal: AuthenticatedPrincipal,
        db: Optional[Session] = None,
        override_mode: Optional[str] = None,
    ) -> AgentRunResponse:
        """Execute agent workflow with scope verification and persistence."""
        # 1. Determine and authorize target user scope
        target_user_id = payload.target_user_id or principal.user_id
        if not principal.is_authorized_for_user(target_user_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Forbidden: You are not authorized to query or execute agent actions for user '{target_user_id}'.",
            )

        settings = get_settings()
        demo_enabled = settings.dev_tokens_enabled
        is_synthetic = is_synthetic_persona_id(target_user_id)

        if is_synthetic and not demo_enabled:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Synthetic demo personas are disabled outside explicitly enabled development/demo mode.",
            )

        if db is not None:
            db_user = db.get(User, target_user_id)
            if not is_synthetic:
                if db_user is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"User account '{target_user_id}' was not found.",
                    )
                if not db_user.is_active:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Account is inactive or deactivated.",
                    )
            elif db_user is not None and not db_user.is_active:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Target account is inactive or deactivated.",
                )

        # 2. Construct correlated request conforming to AgentRequest schema
        request_id = payload.request_id or f"req_{uuid.uuid4().hex[:12]}"
        constraints_dict: Dict[str, Any] = {}
        if payload.constraints:
            constraints_dict["constraints"] = payload.constraints

        agent_request = AgentRequest(
            request_id=request_id,
            query=payload.goal,
            user_id=target_user_id,
            simulation_params=payload.simulation_params,
            constraints=constraints_dict,
        )

        # 3. Execute LangGraph agent with propagated DB session & demo policy
        agent = self.get_agent(mode=override_mode)
        start_time = time.perf_counter()
        agent_response: AgentResponse = agent.run(
            agent_request,
            db=db,
            allow_demo_mode=demo_enabled,
        )
        latency = round(time.perf_counter() - start_time, 4)

        # 4. Parse provider and mode metadata
        provider_mode_str = agent_response.provider_mode or "llm:gemini"
        if ":" in provider_mode_str:
            exec_mode, model_or_provider = provider_mode_str.split(":", 1)
        else:
            exec_mode = provider_mode_str
            model_or_provider = "default"

        if "deterministic_fallback" in model_or_provider.lower():
            exec_mode = "deterministic_fallback"
            provider_name = "deterministic_fallback"
        else:
            provider_name = (
                "gemini"
                if "gemini" in model_or_provider.lower()
                else ("mock" if "mock" in model_or_provider.lower() else "deterministic")
            )
        model_name = model_or_provider

        # 5. Extract telemetry and complete snapshot for persistence & response
        tools_called = []
        for step in (agent_response.execution_trace or []):
            if step.get("step") in ("execute_tool", "execute_tools", "policy_rejected") or "tool" in step:
                tool_entry: Dict[str, Any] = {
                    "tool_name": step.get("tool") or step.get("tool_name", "unknown"),
                    "status": str(step.get("status", "UNKNOWN")).upper(),
                    "executed": bool(
                        step.get(
                            "executed",
                            step.get("step") in ("execute_tool", "execute_tools")
                            and str(step.get("status", "")).upper() != "REJECTED",
                        )
                    ),
                    "duration_ms": step.get("duration_ms", 0.0),
                    "data_source": normalize_data_provenance(step.get("data_source")),
                    "training_data_source": normalize_training_provenance(step.get("training_data_source")),
                    "personalization_scope": normalize_personalization_scope(step.get("personalization_scope")),
                }
                if step.get("error_message"):
                    tool_entry["error_message"] = str(step["error_message"])[:250]
                tools_called.append(tool_entry)

        data_source = normalize_data_provenance(getattr(agent_response, "data_source", None))
        training_data_source = normalize_training_provenance(
            getattr(agent_response, "training_data_source", None)
        )
        personalization_scope = normalize_personalization_scope(
            getattr(agent_response, "personalization_scope", None)
        )

        sim_output = None
        if agent_response.simulation_results and len(agent_response.simulation_results) > 0:
            sim_output = agent_response.simulation_results[0]

        simulation_performed = bool(agent_response.simulation_results)
        verification_passed = bool(
            agent_response.verification is not None and agent_response.verification.is_verified
        )

        verif_dict = (
            agent_response.verification.model_dump(mode="json")
            if agent_response.verification is not None
            else {
                "is_verified": False,
                "verification_status": "unverified",
                "analytical_verification": False,
                "unsupported_claims": [],
                "disclosed_limitations": ["Verification record was not generated for this execution."],
                "missing_evidence": [],
            }
        )
        persisted_verif_dict = {
            k: v
            for k, v in verif_dict.items()
            if k not in ("sanitized_response", "sanitized_findings")
        }

        fallback_used = bool(
            "deterministic_fallback" in provider_mode_str.lower()
            or any(
                step.get("used_fallback")
                for step in (agent_response.execution_trace or [])
                if isinstance(step, dict)
            )
        )

        # Build disclaimer
        base_disclaimer = "AI Cognitive Digital Twin experimental research twin. Observational findings only; strictly non-clinical and non-causal."
        if agent_response.limitations_and_uncertainty:
            disclaimer_text = f"{base_disclaimer} " + " ".join(agent_response.limitations_and_uncertainty)
        else:
            disclaimer_text = base_disclaimer

        status_str = agent_response.status.value.upper()
        error_dict = None
        if agent_response.status in (ExecutionStatus.FAILED, ExecutionStatus.REJECTED):
            error_dict = {
                "category": status_str,
                "message": agent_response.summary,
            }

        # 6. Persist complete execution snapshot if DB session is provided; fail closed if persistence fails
        if db is not None:
            persisted = HistoryService.create_record(
                db=db,
                request_id=request_id,
                user_id=target_user_id,
                status=status_str,
                user_goal=payload.goal,
                provider=provider_name,
                model=model_name,
                execution_mode=exec_mode,
                execution_latency=latency,
                tools_called=tools_called,
                findings_count=len(agent_response.findings),
                recommendations_count=len(agent_response.recommendations or []),
                simulation_performed=simulation_performed,
                verification_passed=verification_passed,
                findings_summary=agent_response.summary,
                error_category=status_str if error_dict else None,
                error_message=agent_response.summary if error_dict else None,
                provider_mode=provider_mode_str,
                fallback_used=fallback_used,
                findings=list(agent_response.findings),
                recommendations=list(agent_response.recommendations or []),
                simulation_result=sim_output,
                verification_details=persisted_verif_dict,
                data_source=data_source,
                training_data_source=training_data_source,
                personalization_scope=personalization_scope,
                disclaimer=disclaimer_text,
                error_detail=error_dict,
            )
            if persisted is None:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Failed to persist agent execution audit snapshot.",
                )

        return AgentRunResponse(
            request_id=request_id,
            user_id=target_user_id,
            status=status_str,
            execution_mode=exec_mode,
            provider=provider_name,
            model=model_name,
            execution_latency=latency,
            summary=agent_response.summary,
            findings=agent_response.findings,
            recommendations=agent_response.recommendations or [],
            simulation_result=sim_output,
            verification=verif_dict,
            data_source=data_source,
            training_data_source=training_data_source,
            personalization_scope=personalization_scope,
            execution_trace_summary=agent_response.execution_trace or [],
            disclaimer=disclaimer_text,
            error=error_dict,
        )


# Global service singleton
agent_service = AgentService()
