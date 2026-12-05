import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { AuthProvider } from '../context/AuthContext';
import { DemoProvider } from '../context/DemoContext';
import { AgentWorkspacePage } from '../pages/AgentWorkspacePage';
import { ExecutionHistoryPage } from '../pages/ExecutionHistoryPage';
import { apiClient, ApiClientError } from '../services/api';
import type {
  AgentRunResponse,
  HistoryDetailResponse,
  HistoryListResponse,
  UserProfile,
} from '../types/api';

const makeUser = (overrides: Partial<UserProfile> = {}): UserProfile =>
  ({
    id: 'user-agent-1',
    username: 'agentuser',
    display_name: 'Agent Live User',
    is_active: true,
    created_at: '2026-04-01T00:00:00Z',
    roles: ['user'],
    authorized_scopes: ['user-agent-1'],
    ...overrides,
  }) as UserProfile;

const makeHistoryList = (items: HistoryListResponse['items'] = []): HistoryListResponse => ({
  total: items.length,
  limit: 8,
  offset: 0,
  items,
});

const makeAgentResponse = (overrides: Partial<AgentRunResponse> = {}): AgentRunResponse => ({
  request_id: 'req_live_001',
  user_id: 'user-agent-1',
  status: 'COMPLETED',
  execution_mode: 'llm',
  provider: 'gemini',
  model: 'gemini-2.0-flash',
  execution_latency: 0.85,
  summary: 'Real persisted telemetry shows 5.2h average daily focus with balanced recovery.',
  findings: ['Mean focus duration measured at 5.2 hours/day across 14 observations.'],
  recommendations: [],
  simulation_result: null,
  verification: {
    is_verified: true,
    verification_status: 'verified',
    analytical_verification: true,
    unsupported_claims: [],
    disclosed_limitations: ['Observational non-clinical twin analysis.'],
    missing_evidence: [],
  },
  data_source: 'real_user_telemetry',
  training_data_source: 'synthetic_cohort',
  personalization_scope: 'user_observations_and_global_model',
  execution_trace_summary: [
    {
      step: 'execute_tools',
      tool: 'get_behavioral_summary',
      status: 'success',
      executed: true,
      duration_ms: 42.5,
      data_source: 'real_user_telemetry',
    },
  ],
  disclaimer: 'Non-clinical and non-causal digital twin disclaimer.',
  error: null,
  ...overrides,
});

function renderWorkspace() {
  return render(
    <MemoryRouter>
      <AuthProvider>
        <DemoProvider>
          <AgentWorkspacePage />
        </DemoProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
}

function renderHistoryPage() {
  return render(
    <MemoryRouter>
      <AuthProvider>
        <DemoProvider>
          <ExecutionHistoryPage />
        </DemoProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe('AgentWorkspacePage & ExecutionHistoryPage — Milestone 2.4.6 Integration', () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    sessionStorage.setItem('ai_twin_auth_token', 'test-jwt-token');
    vi.spyOn(apiClient, 'getCurrentUser').mockResolvedValue(makeUser());
  });

  afterEach(() => {
    vi.restoreAllMocks();
    localStorage.clear();
    sessionStorage.clear();
  });

  it('executes authenticated real-user agent turn without target_user_id, displays provenance & history, and has no demo fallback', async () => {
    const histSpy = vi
      .spyOn(apiClient, 'getHistory')
      .mockResolvedValueOnce(makeHistoryList([]))
      .mockResolvedValueOnce(
        makeHistoryList([
          {
            id: 'h-live-1',
            request_id: 'req_live_001',
            user_id: 'user-agent-1',
            status: 'COMPLETED',
            user_goal: 'Evaluate real focus patterns',
            provider: 'gemini',
            model: 'gemini-2.0-flash',
            execution_mode: 'llm',
            execution_latency: 0.85,
            findings_count: 1,
            recommendations_count: 0,
            simulation_performed: false,
            verification_passed: true,
            created_at: '2026-05-20T12:00:00Z',
          },
        ]),
      );

    const runSpy = vi.spyOn(apiClient, 'runAgent').mockResolvedValue(makeAgentResponse());

    renderWorkspace();

    expect(await screen.findByText('No Agent Executions Recorded Yet')).toBeInTheDocument();
    expect(screen.queryByText(/Balanced Work Pattern Scenario/i)).not.toBeInTheDocument();
    expect(screen.queryByText('VERIFIED')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Execute Agent Turn/i }));

    await waitFor(() => {
      expect(runSpy).toHaveBeenCalledTimes(1);
    });
    const payload = runSpy.mock.calls[0][0] as unknown as Record<string, unknown>;
    expect(payload).toHaveProperty('goal');
    expect(payload).not.toHaveProperty('target_user_id');

    expect(
      await screen.findByText(/Real persisted telemetry shows 5\.2h average daily focus/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/Verification Status:/i)).toBeInTheDocument();
    expect(screen.getAllByText('VERIFIED').length).toBeGreaterThan(0);
    expect(screen.getAllByText('real_user_telemetry').length).toBeGreaterThan(0);
    expect(screen.getByText('synthetic_cohort')).toBeInTheDocument();
    expect(screen.getByText('user_observations_and_global_model')).toBeInTheDocument();
    expect(screen.getByText('get_behavioral_summary')).toBeInTheDocument();
    expect(screen.getByText('43 ms')).toBeInTheDocument();

    await waitFor(() => {
      expect(histSpy).toHaveBeenCalledTimes(2);
    });
    expect(await screen.findByText('Evaluate real focus patterns')).toBeInTheDocument();
  });

  it('inspects persisted user-scoped execution detail and isolates accounts on switch', async () => {
    const histSpy = vi.spyOn(apiClient, 'getHistory').mockResolvedValue(
      makeHistoryList([
        {
          id: 'h-10',
          request_id: 'req_persisted_10',
          user_id: 'user-agent-1',
          status: 'COMPLETED',
          user_goal: 'Inspect weekly baseline consistency',
          provider: 'gemini',
          model: 'gemini-2.0-flash',
          execution_mode: 'llm',
          execution_latency: 0.42,
          findings_count: 2,
          recommendations_count: 1,
          simulation_performed: false,
          verification_passed: true,
          created_at: '2026-05-20T14:00:00Z',
        },
      ]),
    );

    const detailSpy = vi.spyOn(apiClient, 'getHistoryDetail').mockResolvedValue({
      id: 'h-10',
      request_id: 'req_persisted_10',
      user_id: 'user-agent-1',
      status: 'COMPLETED',
      user_goal: 'Inspect weekly baseline consistency',
      provider: 'gemini',
      model: 'gemini-2.0-flash',
      execution_mode: 'llm',
      execution_latency: 0.42,
      findings_count: 2,
      recommendations_count: 1,
      simulation_performed: false,
      verification_passed: true,
      findings_summary: 'Persisted audit summary from real telemetry.',
      data_source: 'real_user_telemetry',
      training_data_source: 'not_applicable',
      personalization_scope: 'user_observations_only',
      tools_called: [
        {
          tool_name: 'detect_behavioral_drift',
          status: 'SUCCESS',
          executed: true,
          duration_ms: 19,
          data_source: 'real_user_telemetry',
        },
      ],
      created_at: '2026-05-20T14:00:00Z',
    } as HistoryDetailResponse);

    const { unmount } = renderWorkspace();

    const inspectBtn = await screen.findByRole('button', { name: /Inspect Trace/i });
    fireEvent.click(inspectBtn);

    await waitFor(() => {
      expect(detailSpy).toHaveBeenCalledWith('req_persisted_10');
    });
    expect(await screen.findByText('Persisted Execution Detail')).toBeInTheDocument();
    expect(screen.getByText('Persisted audit summary from real telemetry.')).toBeInTheDocument();
    expect(screen.getByText('detect_behavioral_drift')).toBeInTheDocument();
    unmount();

    // Switch authenticated user -> scoped history reloaded
    vi.spyOn(apiClient, 'getCurrentUser').mockResolvedValue(
      makeUser({ id: 'user-agent-2', display_name: 'Isolated User Two' }),
    );
    histSpy.mockResolvedValueOnce(makeHistoryList([]));

    renderWorkspace();
    expect(await screen.findByText('Isolated User Two')).toBeInTheDocument();
    expect(await screen.findByText('No Agent Executions Recorded Yet')).toBeInTheDocument();
    expect(screen.queryByText('Persisted audit summary from real telemetry.')).not.toBeInTheDocument();
  });

  it('displays partial execution, insufficient_evidence verification, and deterministic_fallback attribution honestly', async () => {
    vi.spyOn(apiClient, 'getHistory').mockResolvedValue(makeHistoryList([]));
    vi.spyOn(apiClient, 'runAgent').mockResolvedValue(
      makeAgentResponse({
        request_id: 'req_fallback_01',
        status: 'PARTIAL',
        execution_mode: 'deterministic_fallback',
        provider: 'deterministic_fallback',
        model: 'deterministic-template-fallback',
        summary: 'Deterministic fallback synthesis: insufficient consecutive observations for forecasting.',
        findings: [],
        verification: {
          is_verified: false,
          verification_status: 'insufficient_evidence',
          analytical_verification: false,
          unsupported_claims: ['Unverified projected score 99.9 removed'],
          disclosed_limitations: ['Gemini provider quota unavailable; deterministic fallback synthesis used.'],
          missing_evidence: ['predict_productivity'],
        },
        data_source: 'real_user_telemetry',
        training_data_source: 'not_applicable',
        personalization_scope: 'user_observations_only',
        execution_trace_summary: [
          {
            step: 'execute_tools',
            tool: 'predict_productivity',
            status: 'insufficient_data',
            executed: true,
            duration_ms: 8.0,
            data_source: 'real_user_telemetry',
          },
        ],
      }),
    );

    renderWorkspace();
    fireEvent.click(await screen.findByRole('button', { name: /Execute Agent Turn/i }));

    expect(await screen.findByText('Deterministic Fallback Active')).toBeInTheDocument();
    expect(screen.getByText('PARTIAL')).toBeInTheDocument();
    expect(screen.getByText('INSUFFICIENT_EVIDENCE')).toBeInTheDocument();
    expect(screen.getByText(/Unverified projected score 99\.9 removed/i)).toBeInTheDocument();
    expect(screen.getByText('INSUFFICIENT_DATA')).toBeInTheDocument();
  });

  it('displays policy-rejected execution, (Not Executed) tool indicator, and API error alerts cleanly', async () => {
    const histSpy = vi
      .spyOn(apiClient, 'getHistory')
      .mockRejectedValueOnce(new ApiClientError(503, 'History audit store unavailable'))
      .mockResolvedValue(makeHistoryList([]));

    vi.spyOn(apiClient, 'runAgent').mockResolvedValue(
      makeAgentResponse({
        request_id: 'req_rej_01',
        status: 'REJECTED',
        summary: 'Policy rejected requested cross-user tool invocation.',
        findings: [],
        verification: {
          is_verified: false,
          verification_status: 'rejected',
          analytical_verification: false,
          unsupported_claims: [],
          disclosed_limitations: ['Tool call blocked by authorization policy.'],
        },
        data_source: 'unknown',
        training_data_source: 'unknown',
        personalization_scope: 'unknown',
        execution_trace_summary: [
          {
            step: 'policy_rejected',
            tool: 'get_behavioral_summary',
            status: 'rejected',
            executed: false,
            duration_ms: 0,
            data_source: 'unknown',
          },
        ],
        error: {
          category: 'REJECTED',
          message: 'Unauthorized cross-user scope.',
        },
      }),
    );

    renderWorkspace();

    expect(await screen.findByText('Unable to Load Execution History')).toBeInTheDocument();
    expect(screen.getByText(/History audit store unavailable/i)).toBeInTheDocument();
    expect(screen.queryByText(/Balanced Work Pattern Scenario/i)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Retry Request/i }));
    expect(await screen.findByText('No Agent Executions Recorded Yet')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Execute Agent Turn/i }));
    expect(await screen.findByText(/Unauthorized cross-user scope/i)).toBeInTheDocument();
    expect(screen.getByText('(Not Executed)')).toBeInTheDocument();
    expect(screen.getAllByText('REJECTED').length).toBeGreaterThan(0);
    expect(histSpy).toHaveBeenCalledTimes(3);
  });

  it('keeps ExecutionHistoryPage live mode free of synthetic fallback and separates explicit demo mode cleanly', async () => {
    // 1. Live mode with empty history -> EmptyState, zero synthetic persona leakage
    const histSpy = vi.spyOn(apiClient, 'getHistory').mockResolvedValue(makeHistoryList([]));

    const { unmount } = renderHistoryPage();
    expect(await screen.findByText('No Execution Records Found')).toBeInTheDocument();
    expect(screen.queryByText(/Balanced Work Pattern Scenario/i)).not.toBeInTheDocument();
    unmount();

    // 2. Explicit Demo Mode on AgentWorkspacePage -> shows synthetic fixture, Use Live Data restores real fetch
    localStorage.setItem('cognitive_twin_demo_mode', 'true');
    histSpy.mockClear();

    renderWorkspace();
    expect(
      await screen.findByText(/Synthetic Demo Preview · Balanced Work Pattern Scenario/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/Synthetic Demo Mode:/i)).toBeInTheDocument();
    expect(histSpy).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: /Use Live Data/i }));

    await waitFor(() => {
      expect(histSpy).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByText('No Agent Executions Recorded Yet')).toBeInTheDocument();
  });

  it('renders complete persisted snapshot in ExecutionHistoryPage modal (findings, rec evidence, simulation, verification, provenance)', async () => {
    vi.spyOn(apiClient, 'getHistory').mockResolvedValue(
      makeHistoryList([
        {
          id: 'h-snap-1',
          request_id: 'req_snap_full',
          user_id: 'user-agent-1',
          status: 'PARTIAL',
          user_goal: 'Evaluate focus recommendations and counterfactual simulation',
          provider: 'deterministic_fallback',
          model: 'deterministic-template',
          execution_mode: 'deterministic_fallback',
          execution_latency: 0.52,
          findings_count: 1,
          recommendations_count: 1,
          simulation_performed: true,
          verification_passed: false,
          created_at: '2026-11-29T10:00:00Z',
        },
      ]),
    );

    vi.spyOn(apiClient, 'getHistoryDetail').mockResolvedValue({
      id: 'h-snap-1',
      request_id: 'req_snap_full',
      user_id: 'user-agent-1',
      status: 'PARTIAL',
      user_goal: 'Evaluate focus recommendations and counterfactual simulation',
      provider: 'deterministic_fallback',
      model: 'deterministic-template',
      execution_mode: 'deterministic_fallback',
      provider_mode: 'llm:deterministic_fallback',
      fallback_used: true,
      execution_latency: 0.52,
      findings_count: 1,
      recommendations_count: 1,
      simulation_performed: true,
      verification_passed: false,
      snapshot_complete: true,
      findings_summary: 'Persisted fallback summary.',
      findings: ['Focus averaged 5.1 hours/day across 10 observations.'],
      recommendations: [
        {
          rec_id: 'REC-01',
          title: 'Consolidate morning focus blocks',
          category: 'Focus',
          priority_score: 0.88,
          action: 'Protect a 90-minute uninterrupted block before noon.',
          rationale: 'Interruptions averaged 7/day during focus hours.',
          observed_evidence: { mean_interruptions: 7.0, observed_days: 10 },
        },
      ],
      simulation_result: {
        task_type: 'regression',
        baseline_productivity: 71.2,
        simulated_productivity: 79.6,
        delta: 8.4,
        out_of_distribution_warnings: ['Simulated focus near upper observed quartile.'],
      },
      verification: {
        is_verified: false,
        verification_status: 'partially_verified',
        analytical_verification: false,
        unsupported_claims: ['Unverified ceiling projection removed'],
        disclosed_limitations: ['Provider timed out; deterministic fallback used.'],
        missing_evidence: ['forecasting_lstm'],
      },
      data_source: 'real_user_telemetry',
      training_data_source: 'synthetic_cohort',
      personalization_scope: 'user_observations_and_global_model',
      tools_called: [
        {
          tool_name: 'generate_recommendations',
          status: 'SUCCESS',
          executed: true,
          duration_ms: 24,
          data_source: 'real_user_telemetry',
          training_data_source: 'not_applicable',
          personalization_scope: 'user_observations_only',
        },
      ],
      disclaimer: 'Non-clinical observational research output.',
      created_at: '2026-11-29T10:00:00Z',
    } as HistoryDetailResponse);

    renderHistoryPage();

    const inspectBtn = await screen.findByRole('button', { name: /Inspect/i });
    fireEvent.click(inspectBtn);

    expect(
      await screen.findByText('Focus averaged 5.1 hours/day across 10 observations.'),
    ).toBeInTheDocument();
    expect(screen.getByText('Consolidate morning focus blocks')).toBeInTheDocument();
    expect(screen.getByText(/mean_interruptions: 7/i)).toBeInTheDocument();
    expect(screen.getByText('79.6')).toBeInTheDocument();
    expect(screen.getByText('+8.40')).toBeInTheDocument();
    expect(screen.getByText(/Unverified ceiling projection removed/i)).toBeInTheDocument();
    expect(screen.getByText(/Missing Evidence:/i)).toBeInTheDocument();
    expect(screen.getByText(/Yes \(Deterministic Fallback\)/i)).toBeInTheDocument();
    expect(screen.getByText('Non-clinical observational research output.')).toBeInTheDocument();
  });

  it('renders explicit unavailable states for legacy historical records without snapshot columns', async () => {
    vi.spyOn(apiClient, 'getHistory').mockResolvedValue(
      makeHistoryList([
        {
          id: 'h-legacy',
          request_id: 'req_legacy_plain',
          user_id: 'user-agent-1',
          status: 'COMPLETED',
          user_goal: 'Legacy summary check',
          provider: 'gemini',
          model: 'gemini-2.5-flash',
          execution_mode: 'llm',
          execution_latency: 0.3,
          findings_count: 2,
          recommendations_count: 1,
          simulation_performed: true,
          verification_passed: true,
          created_at: '2026-11-01T10:00:00Z',
        },
      ]),
    );

    vi.spyOn(apiClient, 'getHistoryDetail').mockResolvedValue({
      id: 'h-legacy',
      request_id: 'req_legacy_plain',
      user_id: 'user-agent-1',
      status: 'COMPLETED',
      user_goal: 'Legacy summary check',
      provider: 'gemini',
      model: 'gemini-2.5-flash',
      execution_mode: 'llm',
      execution_latency: 0.3,
      findings_count: 2,
      recommendations_count: 1,
      simulation_performed: true,
      verification_passed: true,
      snapshot_complete: false,
      findings_summary: 'Legacy plain text summary only.',
      findings: null,
      recommendations: null,
      simulation_result: null,
      verification: null,
      data_source: null,
      training_data_source: null,
      personalization_scope: null,
      tools_called: [],
      created_at: '2026-11-01T10:00:00Z',
    } as HistoryDetailResponse);

    renderHistoryPage();

    fireEvent.click(await screen.findByRole('button', { name: /Inspect/i }));

    expect(await screen.findByText(/Legacy Audit Record:/i)).toBeInTheDocument();
    expect(
      screen.getByText(/Structured findings snapshot unavailable for legacy execution record/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Detailed recommendations snapshot unavailable for legacy execution record/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Detailed simulation snapshot unavailable for legacy execution record/i),
    ).toBeInTheDocument();
    expect(screen.getAllByText('Unavailable (Legacy)').length).toBe(3);
  });
});
