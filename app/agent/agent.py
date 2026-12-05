"""LangGraph-orchestrated Cognitive Digital Twin Agent."""

from contextvars import ContextVar
from dataclasses import dataclass
import time
from typing import Any, Dict, List, Optional
from langgraph.graph import END, StateGraph

from app.agent.executor import ToolExecutor
from app.agent.models import (
    AgentMode,
    AgentPlan,
    AgentRequest,
    AgentResponse,
    DataProvenance,
    ExecutionStatus,
    PersonalizationScope,
    ToolCallProposal,
    ToolExecutionResult,
    ToolExecutionStatus,
    TrainingDataProvenance,
    VerificationFindings,
    aggregate_provenance_from_results,
    build_deterministic_synthesis,
)
from app.agent.planner import AgentPlanner, DeterministicPlanner
from app.agent.policies import (
    enforce_resource_limits,
    validate_tool_arguments,
    validate_tool_name,
    validate_user_scope,
)
from app.agent.providers import BaseLLMProvider
from app.agent.providers.factory import ProviderFactory
from app.agent.state import AgentState
from app.agent.tools import is_synthetic_persona_id
from app.agent.verification import EvidenceVerifier
from app.core.config import get_settings
from app.db.models.user import User


@dataclass(frozen=True)
class _AgentRunScope:
    db: Optional[Any] = None
    allow_demo_mode: Optional[bool] = None


_AGENT_RUN_SCOPE: ContextVar[_AgentRunScope] = ContextVar(
    "agent_run_scope",
    default=_AgentRunScope(),
)


class CognitiveTwinAgent:
    """Production LangGraph agent for behavioral intelligence, drift detection, and what-if simulation."""

    def __init__(
        self,
        provider: Optional[BaseLLMProvider] = None,
        mode: Optional[str] = None,
        model_id: Optional[str] = None,
        api_key: Optional[str] = None,
        max_steps: Optional[int] = None,
        max_tool_calls: Optional[int] = None,
        mock_behavior: str = "normal",
    ):
        settings = get_settings()
        self.mode = mode or settings.agent_mode
        self.max_steps = max_steps or settings.agent_max_steps
        self.max_tool_calls = max_tool_calls or settings.agent_max_tool_calls

        # Resolve provider
        if provider:
            self.provider = provider
        else:
            self.provider = ProviderFactory.create_provider(
                mode=self.mode,
                model_id=model_id,
                api_key=api_key,
                mock_behavior=mock_behavior,
            )

        self.planner = AgentPlanner(self.provider)
        self.executor = ToolExecutor()
        self.verifier = EvidenceVerifier()

        # Build and compile LangGraph StateGraph
        self.graph = self._build_graph().compile()

    def _build_graph(self) -> StateGraph:
        """Construct the LangGraph state machine with verified nodes and conditional edges."""
        builder = StateGraph(AgentState)

        # 1. Register nodes
        builder.add_node("validate_request", self._node_validate_request)
        builder.add_node("plan_step", self._node_plan_step)
        builder.add_node("policy_check", self._node_policy_check)
        builder.add_node("execute_tools", self._node_execute_tools)
        builder.add_node("evaluate_progress", self._node_evaluate_progress)
        builder.add_node("synthesize_response", self._node_synthesize_response)
        builder.add_node("verify_results", self._node_verify_results)
        builder.add_node("generate_final_response", self._node_generate_final_response)

        # 2. Set entry point
        builder.set_entry_point("validate_request")

        # 3. Add conditional edges:
        # Plan -> Policy Check -> Execute Tools -> Synthesize Final Response -> Verify Final Response -> Finalize API Response
        builder.add_conditional_edges(
            "validate_request",
            self._route_after_validation,
            {
                "valid": "plan_step",
                "invalid": "synthesize_response",
            },
        )

        builder.add_conditional_edges(
            "plan_step",
            self._route_after_planning,
            {
                "has_tools": "policy_check",
                "clarification": "synthesize_response",
                "no_tools": "synthesize_response",
            },
        )

        builder.add_conditional_edges(
            "policy_check",
            self._route_after_policy,
            {
                "execute": "execute_tools",
                "skip": "synthesize_response",
            },
        )

        builder.add_edge("execute_tools", "evaluate_progress")

        builder.add_conditional_edges(
            "evaluate_progress",
            self._route_after_evaluation,
            {
                "continue": "plan_step",
                "done": "synthesize_response",
            },
        )

        builder.add_edge("synthesize_response", "verify_results")
        builder.add_edge("verify_results", "generate_final_response")
        builder.add_edge("generate_final_response", END)

        return builder

    # -------------------------------------------------------------------------
    # Node Implementations
    # -------------------------------------------------------------------------

    def _node_validate_request(self, state: AgentState) -> Dict[str, Any]:
        """Validate input parameters, DB account status, and authorization boundaries."""
        user_id = state.get("user_id")
        is_valid_user, user_err = validate_user_scope(user_id, user_id)

        scope = _AGENT_RUN_SCOPE.get()
        demo_enabled = (
            scope.allow_demo_mode
            if scope.allow_demo_mode is not None
            else get_settings().dev_tokens_enabled
        )

        if is_valid_user and user_id is not None:
            is_synthetic = is_synthetic_persona_id(user_id)
            if is_synthetic and not demo_enabled:
                is_valid_user = False
                user_err = (
                    f"Synthetic demo persona '{user_id}' is disabled outside explicitly enabled "
                    "development/demo mode."
                )
            elif scope.db is not None:
                db_user = scope.db.get(User, user_id)
                if not is_synthetic:
                    if db_user is None:
                        is_valid_user = False
                        user_err = f"User account '{user_id}' was not found or has been deleted."
                    elif not db_user.is_active:
                        is_valid_user = False
                        user_err = f"User account '{user_id}' is inactive or deactivated."
                elif db_user is not None and not db_user.is_active:
                    is_valid_user = False
                    user_err = f"User account '{user_id}' is inactive or deactivated."

        trace = list(state.get("execution_trace", []))
        trace.append({
            "step": "validate_request",
            "timestamp": time.time(),
            "valid": is_valid_user,
            "user_id": user_id,
        })

        if not is_valid_user:
            return {
                "user_id": user_id,
                "status": ExecutionStatus.REJECTED.value,
                "error": user_err,
                "current_iteration": 0,
                "execution_trace": trace,
            }

        return {
            "user_id": user_id,
            "validated_context": {
                "authenticated_user_id": user_id,
                "is_demo_mode": demo_enabled,
            },
            "status": "in_progress",
            "current_iteration": 0,
            "pending_tool_calls": [],
            "approved_tool_calls": [],
            "rejected_tool_calls": [],
            "tool_results": [],
            "execution_trace": trace,
        }

    def _node_plan_step(self, state: AgentState) -> Dict[str, Any]:
        """Generate tool proposals via LLM or deterministic fallback."""
        curr_iter = state.get("current_iteration", 0) + 1
        req = AgentRequest(
            request_id=state.get("request_id", "req-default"),
            query=state.get("query", ""),
            intent=state.get("intent"),
            user_id=state.get("user_id"),
            simulation_params=state.get("simulation_params"),
            constraints=state.get("constraints", {}),
        )

        trace = list(state.get("execution_trace", []))

        # Check resource limits
        within_limits, limit_err = enforce_resource_limits(
            current_iteration=curr_iter,
            tool_calls_count=len(state.get("tool_results", [])),
            max_steps=state.get("max_steps", self.max_steps),
            max_tool_calls=state.get("max_tool_calls", self.max_tool_calls),
        )

        if not within_limits:
            trace.append({
                "step": "plan_step",
                "timestamp": time.time(),
                "action": "halted_budget",
                "reason": limit_err,
            })
            return {
                "current_iteration": curr_iter,
                "pending_tool_calls": [],
                "error": limit_err,
                "execution_trace": trace,
            }

        prior_results = [
            ToolExecutionResult(**r)
            for r in state.get("tool_results", [])
        ]

        # Call Planner
        planning_fallback_used = bool(state.get("planning_fallback_used", False))
        planning_fallback_error = state.get("planning_fallback_error")
        try:
            if state.get("execution_mode") == AgentMode.DETERMINISTIC.value:
                plan = DeterministicPlanner.plan(req)
            else:
                plan = self.planner.create_plan(req, iteration=curr_iter, prior_results=prior_results)
        except Exception as ex:
            # Fallback to deterministic plan if provider failed; explicitly preserve fallback telemetry
            err_type = type(ex).__name__
            planning_fallback_used = True
            planning_fallback_error = (
                f"LLM planning unavailable ({err_type}); deterministic rule planner applied."
            )
            trace.append({
                "step": "plan_step",
                "timestamp": time.time(),
                "provider_error": str(ex)[:250],
                "fallback": "deterministic",
                "used_fallback": True,
            })
            plan = DeterministicPlanner.plan(req)

        pending = [p.model_dump() for p in plan.planned_tools]
        trace.append({
            "step": "plan_step",
            "timestamp": time.time(),
            "iteration": curr_iter,
            "intent": plan.intent,
            "proposed_tools": [p.tool_name for p in plan.planned_tools],
        })

        return {
            "current_iteration": curr_iter,
            "plan": plan.model_dump(),
            "pending_tool_calls": pending,
            "planning_fallback_used": planning_fallback_used,
            "planning_fallback_error": planning_fallback_error,
            "execution_trace": trace,
        }

    def _node_policy_check(self, state: AgentState) -> Dict[str, Any]:
        """Authorize or reject pending tool calls through application security policy."""
        pending = state.get("pending_tool_calls", [])
        user_id = state.get("user_id")

        approved = []
        rejected = list(state.get("rejected_tool_calls", []))
        tool_results = list(state.get("tool_results", []))
        trace = list(state.get("execution_trace", []))

        for p_dict in pending:
            proposal = ToolCallProposal(**p_dict)
            is_valid, err = validate_tool_arguments(
                proposal.tool_name,
                proposal.arguments,
                requested_user=user_id,
            )
            if is_valid:
                approved.append(proposal.model_dump())
            else:
                rejected.append(proposal.model_dump())
                tool_results.append(
                    ToolExecutionResult(
                        tool_name=proposal.tool_name,
                        status=ToolExecutionStatus.REJECTED,
                        data=None,
                        evidence_summary=f"Policy rejected tool call: {err}",
                        error_message=err,
                    ).model_dump()
                )
                trace.append({
                    "step": "policy_rejected",
                    "timestamp": time.time(),
                    "tool": proposal.tool_name,
                    "status": ToolExecutionStatus.REJECTED.value,
                    "executed": False,
                    "duration_ms": 0.0,
                    "data_source": DataProvenance.UNKNOWN.value,
                    "training_data_source": TrainingDataProvenance.UNKNOWN.value,
                    "personalization_scope": PersonalizationScope.UNKNOWN.value,
                    "error_message": str(err)[:250] if err else None,
                })

        trace.append({
            "step": "policy_check",
            "timestamp": time.time(),
            "approved_count": len(approved),
            "rejected_count": len(rejected),
        })

        return {
            "approved_tool_calls": approved,
            "rejected_tool_calls": rejected,
            "tool_results": tool_results,
            "pending_tool_calls": [],
            "execution_trace": trace,
        }

    def _node_execute_tools(self, state: AgentState) -> Dict[str, Any]:
        """Execute all authorized tool calls in sequence with bound DB/demo scope."""
        approved = state.get("approved_tool_calls", [])
        validated_ctx = state.get("validated_context") or {}
        user_id = validated_ctx.get("authenticated_user_id") or state.get("user_id")
        scope = _AGENT_RUN_SCOPE.get()
        tool_results = list(state.get("tool_results", []))
        trace = list(state.get("execution_trace", []))

        for p_dict in approved:
            proposal = ToolCallProposal(**p_dict)
            res = self.executor.execute(
                proposal,
                authorized_user=user_id,
                db=scope.db,
                allow_demo_mode=validated_ctx.get("is_demo_mode", scope.allow_demo_mode),
            )
            tool_results.append(res.model_dump())
            trace.append({
                "step": "execute_tools",
                "timestamp": time.time(),
                "tool": proposal.tool_name,
                "status": res.status.value,
                "executed": not (res.status == ToolExecutionStatus.REJECTED and res.data is None),
                "duration_ms": res.execution_time_ms,
                "data_source": res.data_source,
                "training_data_source": res.training_data_source,
                "personalization_scope": res.personalization_scope,
                **(
                    {"error_message": str(res.error_message)[:250]}
                    if res.error_message
                    else {}
                ),
            })

        return {
            "approved_tool_calls": [],
            "tool_results": tool_results,
            "execution_trace": trace,
        }

    def _node_evaluate_progress(self, state: AgentState) -> Dict[str, Any]:
        """Evaluate if additional iterations or tool calls are required."""
        trace = list(state.get("execution_trace", []))
        curr_iter = state.get("current_iteration", 0)
        tool_count = len(state.get("tool_results", []))

        trace.append({
            "step": "evaluate_progress",
            "timestamp": time.time(),
            "current_iteration": curr_iter,
            "total_tools_executed": tool_count,
        })

        return {"execution_trace": trace}

    def _node_synthesize_response(self, state: AgentState) -> Dict[str, Any]:
        """Generate candidate response summary and findings prior to evidence verification."""
        req_id = state.get("request_id", "req-unknown")
        query = state.get("query", "")
        plan_dict = state.get("plan") or {}
        tool_results = [
            ToolExecutionResult(**r)
            for r in state.get("tool_results", [])
        ]
        trace = list(state.get("execution_trace", []))

        agg_data_source, agg_training_source, agg_scope = aggregate_provenance_from_results(tool_results)

        if state.get("status") == ExecutionStatus.REJECTED.value:
            summary = f"Request was rejected: {state.get('error')}"
            findings: List[str] = []
            response_kind = "rejected"
            fallback_used = False
            fallback_err = None
            synthesis_provider = self.mode
            agg_data_source = DataProvenance.UNKNOWN.value
            agg_training_source = TrainingDataProvenance.UNKNOWN.value
            agg_scope = PersonalizationScope.UNKNOWN.value
        elif plan_dict.get("requires_clarification"):
            clarif_msg = plan_dict.get("clarification_message") or "Query is ambiguous or unsupported."
            summary = clarif_msg
            findings = []
            response_kind = "rejected" if plan_dict.get("intent") == "adversarial_attempt" else "clarification"
            fallback_used = False
            fallback_err = None
            synthesis_provider = self.mode
            agg_data_source = DataProvenance.UNKNOWN.value
            agg_training_source = TrainingDataProvenance.UNKNOWN.value
            agg_scope = PersonalizationScope.UNKNOWN.value
        else:
            req = AgentRequest(
                request_id=req_id,
                query=query,
                user_id=state.get("user_id"),
            )
            response_kind = "analytical"
            fallback_used = False
            fallback_err = None
            synthesis_provider = getattr(self.provider, "model_id", self.mode)
            try:
                synthesis = self.provider.synthesize_findings(req, tool_results)
                summary = str(synthesis.get("summary") or "")
                findings = [str(f) for f in (synthesis.get("findings") or [])]
                fallback_used = bool(synthesis.get("fallback_used", False))
                if fallback_used:
                    fallback_err = str(
                        synthesis.get("fallback_reason")
                        or "Provider synthesis unavailable; deterministic evidence summary applied."
                    )
                    synthesis_provider = str(
                        synthesis.get("synthesis_provider") or "deterministic_fallback"
                    )
                elif synthesis.get("synthesis_provider"):
                    synthesis_provider = str(synthesis["synthesis_provider"])
                if not summary.strip():
                    fallback_out = build_deterministic_synthesis(req, tool_results, gemini_unavailable=False)
                    summary = fallback_out["summary"]
            except Exception as ex:
                fallback_used = True
                synthesis_provider = "deterministic_fallback"
                fallback_err = (
                    f"Provider synthesis failed ({type(ex).__name__}); deterministic evidence summary applied."
                )
                fallback_out = build_deterministic_synthesis(req, tool_results, gemini_unavailable=True)
                summary = fallback_out["summary"]
                findings = fallback_out["findings"]

        trace.append({
            "step": "synthesize_response",
            "timestamp": time.time(),
            "response_kind": response_kind,
            "findings_count": len(findings),
            "used_fallback": fallback_used,
            "synthesis_provider": synthesis_provider,
            "data_source": agg_data_source,
            "training_data_source": agg_training_source,
            "personalization_scope": agg_scope,
        })

        return {
            "synthesized_summary": summary,
            "synthesized_findings": findings,
            "response_kind": response_kind,
            "synthesis_fallback_used": fallback_used,
            "synthesis_fallback_error": fallback_err,
            "synthesis_provider": synthesis_provider,
            "data_source": agg_data_source,
            "training_data_source": agg_training_source,
            "personalization_scope": agg_scope,
            "execution_trace": trace,
        }

    def _node_verify_results(self, state: AgentState) -> Dict[str, Any]:
        """Run EvidenceVerifier against the actual synthesized summary, findings, and tool results."""
        tool_results = [
            ToolExecutionResult(**r)
            for r in state.get("tool_results", [])
        ]
        trace = list(state.get("execution_trace", []))

        synthesized_summary = state.get("synthesized_summary") or ""
        synthesized_findings = list(state.get("synthesized_findings") or [])
        response_kind = state.get("response_kind") or "analytical"

        verification = self.verifier.verify(
            summary=synthesized_summary,
            findings=synthesized_findings,
            tool_results=tool_results,
            response_kind=response_kind,
        )

        trace.append({
            "step": "verify_results",
            "timestamp": time.time(),
            "is_verified": verification.is_verified,
            "verification_status": verification.verification_status.value,
            "analytical_verification": verification.analytical_verification,
            "unsupported_claims_count": len(verification.unsupported_claims),
            "disclosed_limitations_count": len(verification.disclosed_limitations),
        })

        return {
            "verification_findings": verification.model_dump(),
            "execution_trace": trace,
        }

    def _node_generate_final_response(self, state: AgentState) -> Dict[str, Any]:
        """Assemble typed final AgentResponse contract using verified and sanitized content."""
        req_id = state.get("request_id", "req-unknown")
        query = state.get("query", "")
        plan_dict = state.get("plan") or {}
        tool_results = [
            ToolExecutionResult(**r)
            for r in state.get("tool_results", [])
        ]
        verif_dict = state.get("verification_findings")
        verif = VerificationFindings(**verif_dict) if verif_dict else None
        trace = list(state.get("execution_trace", []))

        raw_summary = state.get("synthesized_summary") or ""
        raw_findings = list(state.get("synthesized_findings") or [])
        final_summary = (
            verif.sanitized_response
            if verif and verif.sanitized_response is not None
            else raw_summary
        )
        final_findings = (
            list(verif.sanitized_findings)
            if verif and verif.sanitized_findings is not None
            else raw_findings
        )

        all_limitations = list(verif.disclosed_limitations if verif else [])
        if state.get("planning_fallback_error"):
            all_limitations.append(str(state["planning_fallback_error"]))
        if state.get("synthesis_fallback_error"):
            all_limitations.append(str(state["synthesis_fallback_error"]))
        if state.get("error"):
            all_limitations.append(state["error"])

        # Check if rejected early
        if state.get("status") == ExecutionStatus.REJECTED.value:
            if not any("rejected" in l.lower() or "authorization" in l.lower() for l in all_limitations):
                all_limitations.append("Request violated input bounds or authorization scope.")
            resp = AgentResponse(
                request_id=req_id,
                query=query,
                status=ExecutionStatus.REJECTED,
                summary=final_summary or f"Request was rejected: {state.get('error')}",
                findings=[],
                limitations_and_uncertainty=all_limitations,
                execution_trace=trace,
                provider_mode=f"{self.mode}:{getattr(self.provider, 'model_id', 'mock')}",
                verification=verif,
            )
            return {"final_response": resp.model_dump(), "status": ExecutionStatus.REJECTED.value}

        # Check if clarification or prompt-injection block triggered at planning
        if plan_dict.get("requires_clarification"):
            if state.get("response_kind") == "rejected":
                all_limitations.append("Request blocked by security policy.")
            elif not any("clarification" in l.lower() for l in all_limitations):
                all_limitations.append("Clarification required before tool execution.")
            resp = AgentResponse(
                request_id=req_id,
                query=query,
                status=ExecutionStatus.PARTIAL,
                summary=final_summary or plan_dict.get("clarification_message") or "Query is ambiguous or unsupported.",
                findings=[],
                limitations_and_uncertainty=all_limitations,
                execution_trace=trace,
                provider_mode=f"{self.mode}:{getattr(self.provider, 'model_id', 'mock')}",
                verification=verif,
            )
            return {"final_response": resp.model_dump(), "status": ExecutionStatus.PARTIAL.value}

        # Extract structured domain objects ONLY from tools that succeeded cleanly
        recs = None
        sims = None
        for r in tool_results:
            if r.status != ToolExecutionStatus.SUCCESS:
                continue
            if isinstance(r.data, dict) and ("error" in r.data or r.data.get("insufficient_data")):
                continue
            if r.tool_name == "generate_recommendations" and r.data:
                recs = r.data.get("recommendations")
            elif r.tool_name == "run_what_if_simulation" and r.data:
                sims = [r.data]

        if not tool_results or any(
            r.status in [ToolExecutionStatus.ERROR, ToolExecutionStatus.REJECTED, ToolExecutionStatus.INSUFFICIENT_DATA]
            for r in tool_results
        ):
            status = ExecutionStatus.PARTIAL
        else:
            status = ExecutionStatus.COMPLETED

        trace.append({
            "step": "generate_final_response",
            "timestamp": time.time(),
            "status": status.value,
        })

        effective_provider_mode = (
            f"{self.mode}:deterministic_fallback"
            if (state.get("synthesis_fallback_used") or state.get("planning_fallback_used"))
            else f"{self.mode}:{getattr(self.provider, 'model_id', 'mock')}"
        )

        agg_data_source, agg_training_source, agg_scope = aggregate_provenance_from_results(tool_results)
        resp = AgentResponse(
            request_id=req_id,
            query=query,
            status=status,
            summary=final_summary,
            findings=final_findings,
            recommendations=recs,
            simulation_results=sims,
            limitations_and_uncertainty=all_limitations,
            execution_trace=trace,
            provider_mode=effective_provider_mode,
            verification=verif,
            data_source=agg_data_source,
            training_data_source=agg_training_source,
            personalization_scope=agg_scope,
        )

        return {"final_response": resp.model_dump(), "status": status.value}

    # -------------------------------------------------------------------------
    # Routing Conditions
    # -------------------------------------------------------------------------

    def _route_after_validation(self, state: AgentState) -> str:
        if state.get("status") == ExecutionStatus.REJECTED.value:
            return "invalid"
        return "valid"

    def _route_after_planning(self, state: AgentState) -> str:
        plan = state.get("plan") or {}
        if plan.get("requires_clarification"):
            return "clarification"
        if len(state.get("pending_tool_calls", [])) > 0:
            return "has_tools"
        return "no_tools"

    def _route_after_policy(self, state: AgentState) -> str:
        if len(state.get("approved_tool_calls", [])) > 0:
            return "execute"
        return "skip"

    def _route_after_evaluation(self, state: AgentState) -> str:
        # Check budget limits
        curr_iter = state.get("current_iteration", 0)
        max_steps = state.get("max_steps", self.max_steps)
        if curr_iter >= max_steps:
            return "done"
        if len(state.get("tool_results", [])) >= state.get("max_tool_calls", self.max_tool_calls):
            return "done"
        if state.get("error"):
            return "done"
        # In single-shot planning or satisfied requests, terminate loop
        return "done"

    # -------------------------------------------------------------------------
    # Public Execution Entrypoint
    # -------------------------------------------------------------------------

    def run(
        self,
        request: AgentRequest,
        db: Optional[Any] = None,
        allow_demo_mode: Optional[bool] = None,
    ) -> AgentResponse:
        """Execute agent workflow through compiled LangGraph engine."""
        initial_state: AgentState = {
            "request_id": request.request_id,
            "query": request.query,
            "user_id": request.user_id,
            "intent": request.intent,
            "simulation_params": request.simulation_params,
            "constraints": request.constraints,
            "validated_context": {},
            "current_iteration": 0,
            "max_steps": self.max_steps,
            "max_tool_calls": self.max_tool_calls,
            "pending_tool_calls": [],
            "approved_tool_calls": [],
            "rejected_tool_calls": [],
            "tool_results": [],
            "execution_trace": [],
            "execution_mode": self.mode,
            "planning_fallback_used": False,
            "planning_fallback_error": None,
            "status": "pending",
            "error": None,
        }

        token = _AGENT_RUN_SCOPE.set(
            _AgentRunScope(db=db, allow_demo_mode=allow_demo_mode)
        )
        try:
            # Run through LangGraph workflow
            final_state = self.graph.invoke(initial_state)
        finally:
            _AGENT_RUN_SCOPE.reset(token)

        resp_dict = final_state.get("final_response")
        if resp_dict:
            return AgentResponse(**resp_dict)

        # Fallback if final_response was not populated
        return AgentResponse(
            request_id=request.request_id,
            query=request.query,
            status=ExecutionStatus.FAILED,
            summary="Workflow completed without populating final response.",
            execution_trace=final_state.get("execution_trace", []),
            provider_mode=f"{self.mode}:{getattr(self.provider, 'model_id', 'mock')}",
        )
