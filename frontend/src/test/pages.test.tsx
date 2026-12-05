import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { OverviewPage } from '../pages/OverviewPage';
import { AgentWorkspacePage } from '../pages/AgentWorkspacePage';
import { SimulationPage } from '../pages/SimulationPage';
import { DriftDetectionPage } from '../pages/DriftDetectionPage';
import { ExecutionHistoryPage } from '../pages/ExecutionHistoryPage';
import { SystemStatusPage } from '../pages/SystemStatusPage';
import { AuthProvider } from '../context/AuthContext';
import { DemoProvider } from '../context/DemoContext';
import { apiClient } from '../services/api';

describe('Page Integration and UI Tests', () => {
  beforeEach(() => {
    vi.restoreAllMocks();

    vi.spyOn(apiClient, 'getHealth').mockResolvedValue({
      status: 'ok',
      environment: 'development',
      version: '1.0.0',
    });

    vi.spyOn(apiClient, 'getReadiness').mockResolvedValue({
      status: 'ready',
      environment: 'development',
      version: '1.0.0',
      components: {
        database: { status: 'ready', latency_ms: 1.5, message: 'Connected' },
        models: { status: 'ready', latency_ms: 2.1, message: 'All models loaded' },
      },
    });

    vi.spyOn(apiClient, 'getCurrentUser').mockResolvedValue({
      id: 'synthetic_user_00',
      username: 'user00',
      display_name: 'Synthetic Twin 00',
      is_active: true,
      created_at: new Date().toISOString(),
      roles: ['user'],
      authorized_scopes: ['synthetic_user_00'],
    });

    vi.spyOn(apiClient, 'getHistory').mockResolvedValue({
      total: 1,
      limit: 10,
      offset: 0,
      items: [
        {
          id: 'hist-001',
          request_id: 'REQ-12345',
          user_id: 'synthetic_user_00',
          status: 'COMPLETED',
          user_goal: 'Analyze focus hours',
          provider: 'mock',
          model: 'champion',
          execution_mode: 'deterministic',
          execution_latency: 0.15,
          findings_count: 2,
          recommendations_count: 1,
          simulation_performed: false,
          verification_passed: true,
          error_category: null,
          findings_summary: 'Focus was 6.2 hours',
          created_at: new Date().toISOString(),
        },
      ],
    });
  });

  it('renders OverviewPage with live metrics and distinguishes liveness from readiness', async () => {
    render(
      <AuthProvider>
        <DemoProvider>
          <MemoryRouter>
            <OverviewPage />
          </MemoryRouter>
        </DemoProvider>
      </AuthProvider>
    );

    // Initial loading state can have multiple elements (e.g. text + sr-only)
    expect(screen.getAllByText(/checking backend diagnostics/i).length).toBeGreaterThan(0);

    // After resolution
    await waitFor(() => {
      expect(screen.getByText('System Overview')).toBeInTheDocument();
      expect(screen.getByText('API Service (Liveness)')).toBeInTheDocument();
      expect(screen.getByText('PostgreSQL Readiness')).toBeInTheDocument();
      expect(screen.getByText('Cognitive Model Engine')).toBeInTheDocument();
      expect(screen.getByText('REQ-12345')).toBeInTheDocument();
    });
  });

  it('renders OverviewPage error state when backend is unreachable', async () => {
    vi.spyOn(apiClient, 'getHealth').mockRejectedValue(new Error('Connection refused'));
    vi.spyOn(apiClient, 'getCurrentUser').mockRejectedValue(new Error('Offline'));

    render(
      <AuthProvider>
        <DemoProvider>
          <MemoryRouter>
            <OverviewPage />
          </MemoryRouter>
        </DemoProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('Backend Connection Warning')).toBeInTheDocument();
      expect(screen.getByText(/connection refused/i)).toBeInTheDocument();
    });
  });

  it('renders AgentWorkspacePage, triggers query submission, and renders response', async () => {
    vi.spyOn(apiClient, 'runAgent').mockResolvedValue({
      request_id: 'REQ-999',
      user_id: 'synthetic_user_00',
      status: 'COMPLETED',
      execution_mode: 'deterministic',
      provider: 'mock',
      model: 'champion',
      execution_latency: 0.25,
      summary: 'Analysis completed: baseline metrics within expected bounds.',
      findings: ['Focus hours: 5.8', 'Interruption frequency: low'],
      recommendations: [{ title: 'Maintain focus blocks', category: 'Focus' }],
      verification: { is_verified: true, unsupported_claims: [], disclosed_limitations: [] },
      execution_trace_summary: [
        { tool_name: 'get_behavioral_summary', status: 'completed', duration_ms: 120 },
      ],
      disclaimer: 'Non-clinical twin simulation',
    });

    render(
      <AuthProvider>
        <DemoProvider>
          <MemoryRouter>
            <AgentWorkspacePage />
          </MemoryRouter>
        </DemoProvider>
      </AuthProvider>
    );

    expect(await screen.findByText('AI Agent Workspace')).toBeInTheDocument();

    const submitBtn = screen.getByRole('button', { name: /execute agent turn/i });
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(
        screen.getByText(/analysis completed: baseline metrics within expected bounds/i)
      ).toBeInTheDocument();
      expect(screen.getAllByText(/get_behavioral_summary/i).length).toBeGreaterThan(0);
    });
  });

  it('renders SimulationPage with parameter controls and baseline/simulated comparison', async () => {
    vi.spyOn(apiClient, 'getSimulationBaseline').mockResolvedValue({
      user_id: 'synthetic_user_00',
      has_data: true,
      data_source: 'real_user_telemetry',
      training_data_source: 'synthetic_cohort',
      personalization_scope: 'user_observations_and_global_model',
      origin_date: '2026-05-10',
      total_available_records: 10,
      baseline_inputs: {
        record_date: '2026-05-10',
        focus_duration_hours: 4.5,
        work_session_duration_hours: 7.0,
        sleep_hours: 7.5,
        screen_time_hours: 7.0,
        interruption_count: 2,
        tasks_planned: 6,
        tasks_completed: 5,
        inactivity_duration_hours: 1.0,
        observed_productivity_score: 76.0,
        work_session_utilization: 0.6429,
        task_completion_rate: 0.8333,
        inactivity_ratio: 0.1429,
      },
      retrospective_baseline_prediction: 68.2,
      forecasting_baseline_prediction: 69.0,
      forecasting_eligible: true,
      forecasting_reason: null,
      parameter_mode_default: 'absolute',
      feature_bounds: {},
      limitations: 'Baseline anchored to real telemetry.',
    });

    const simSpy = vi.spyOn(apiClient, 'runSimulation').mockResolvedValue({
      user_id: 'synthetic_user_00',
      has_data: true,
      insufficient_data: false,
      data_source: 'real_user_telemetry',
      training_data_source: 'synthetic_cohort',
      personalization_scope: 'user_observations_and_global_model',
      task_type: 'retrospective_estimation',
      parameter_mode: 'absolute',
      origin_date: '2026-05-10',
      baseline_prediction: 68.2,
      simulated_prediction: 74.8,
      prediction_delta: 6.6,
      features_modified: ['focus_duration_hours'],
      recalculated_features: ['work_session_utilization'],
      applied_changes: [
        {
          feature: 'focus_duration_hours',
          baseline_value: 4.5,
          simulated_value: 6.0,
          delta: 1.5,
          recalculated: false,
        },
        {
          feature: 'work_session_utilization',
          baseline_value: 0.6429,
          simulated_value: 0.8571,
          delta: 0.2142,
          recalculated: true,
        },
      ],
      baseline_input: { focus_duration_hours: 4.5 },
      simulated_input: { focus_duration_hours: 6.0 },
      is_out_of_distribution: false,
      warnings: [],
      persisted: false,
      non_causal_disclaimer: 'Non-causal statistical disclaimer for counterfactual calculation.',
      limitations: 'Hypothetical only.',
    });

    render(
      <AuthProvider>
        <DemoProvider>
          <MemoryRouter>
            <SimulationPage />
          </MemoryRouter>
        </DemoProvider>
      </AuthProvider>
    );

    expect(await screen.findByText('What-if Simulation Engine')).toBeInTheDocument();

    const runBtn = await screen.findByRole('button', { name: /run model simulation/i });
    fireEvent.click(runBtn);

    await waitFor(() => {
      expect(simSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByText(/estimated productivity impact/i)).toBeInTheDocument();
      expect(screen.getByText(/non-causal statistical disclaimer/i)).toBeInTheDocument();
    });
  });

  it('renders DriftDetectionPage and executes covariate shift test', async () => {
    const driftSpy = vi.spyOn(apiClient, 'getTelemetryDrift').mockResolvedValue({
      user_id: 'synthetic_user_00',
      has_data: true,
      data_source: 'real_user_telemetry',
      evaluation_date: '2026-05-21',
      available_date_range: { start: '2026-05-01', end: '2026-05-21' },
      total_available_records: 21,
      reference_window_days: 14,
      comparison_window_days: 7,
      reference_window: { start: '2026-05-01', end: '2026-05-14' },
      comparison_window: { start: '2026-05-15', end: '2026-05-21' },
      reference_sample_count: 14,
      comparison_sample_count: 7,
      overall_status: 'no_drift',
      evaluated_features_count: 1,
      drifted_features_count: 0,
      strong_drift_features: [],
      tentative_drift_features: [],
      insufficient_data_features: [],
      methodology: {
        hypothesis_test: 'Two-sided Mann-Whitney U (non-parametric rank-sum test)',
        multiple_testing_correction: 'Benjamini-Hochberg FDR step-up procedure',
        effect_size_metric: "Cohen's d (standardized mean difference)",
        divergence_metrics: ['Population Stability Index (PSI)', 'Wasserstein-1 Distance'],
        significance_alpha: 0.05,
        moderate_effect_threshold: 0.5,
        strong_effect_threshold: 0.8,
        psi_moderate_threshold: 0.1,
        psi_strong_threshold: 0.25,
        min_reference_samples: 7,
        min_comparison_samples: 4,
      },
      feature_results: [
        {
          feature: 'focus_duration_hours',
          label: 'Focus Duration',
          unit: 'hours/day',
          status: 'no_drift',
          direction: 'stable',
          reference_summary: { count: 14, mean: 4.8, std: 0.3, median: 4.8 },
          comparison_summary: { count: 7, mean: 4.75, std: 0.35, median: 4.7 },
          mean_difference: -0.05,
          median_difference: -0.1,
          change_pct: -1.0,
          cohens_d: -0.15,
          wasserstein_distance: 0.12,
          psi: 0.04,
          p_value_raw: 0.62,
          p_value_adjusted: 0.62,
          is_statistically_significant: false,
          is_practically_meaningful: false,
          rationale: 'No drift detected: distribution metrics are stable.',
        },
      ],
      longitudinal_windows: [
        {
          window_start: '2026-05-01',
          window_end: '2026-05-14',
          label: '05-01..05-14',
          sample_count: 14,
          avg_focus_hours: 4.8,
          avg_productivity_score: 78.0,
          productivity_std: 3.1,
          mean_completion_rate: 0.84,
        },
        {
          window_start: '2026-05-15',
          window_end: '2026-05-21',
          label: '05-15..05-21',
          sample_count: 7,
          avg_focus_hours: 4.75,
          avg_productivity_score: 77.5,
          productivity_std: 2.9,
          mean_completion_rate: 0.83,
        },
      ],
      summary_narrative: 'No behavioural drift detected across 1 monitored feature.',
      limitations: 'Observational non-clinical drift assessment.',
    });

    render(
      <AuthProvider>
        <DemoProvider>
          <MemoryRouter>
            <DriftDetectionPage />
          </MemoryRouter>
        </DemoProvider>
      </AuthProvider>
    );

    expect(await screen.findByText('Behavioural Drift Detection')).toBeInTheDocument();
    expect(await screen.findByText(/feature-level statistical shift diagnostics/i)).toBeInTheDocument();

    const testBtn = screen.getByRole('button', { name: /re-evaluate drift hypothesis/i });
    fireEvent.click(testBtn);

    await waitFor(() => {
      expect(driftSpy).toHaveBeenCalledTimes(2);
      expect(screen.getByText(/statistical methodology & scientific transparency/i)).toBeInTheDocument();
    });
  });

  it('renders ExecutionHistoryPage and opens inspect modal on click', async () => {
    vi.spyOn(apiClient, 'getHistoryDetail').mockResolvedValue({
      id: 'hist-001',
      request_id: 'REQ-12345',
      user_id: 'synthetic_user_00',
      status: 'COMPLETED',
      user_goal: 'Analyze focus hours',
      provider: 'mock',
      model: 'champion',
      execution_mode: 'deterministic',
      execution_latency: 0.15,
      findings_count: 2,
      recommendations_count: 1,
      simulation_performed: false,
      verification_passed: true,
      findings_summary: 'Detailed focus hours breakdown',
      created_at: new Date().toISOString(),
      tools_called: [{ tool_name: 'get_behavioral_summary', status: 'completed', duration_ms: 45 }],
      error_message: null,
    });

    render(
      <AuthProvider>
        <DemoProvider>
          <MemoryRouter>
            <ExecutionHistoryPage />
          </MemoryRouter>
        </DemoProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('Execution Audit History')).toBeInTheDocument();
      expect(screen.getByText('REQ-12345')).toBeInTheDocument();
    });

    const inspectBtn = screen.getByRole('button', { name: /inspect/i });
    fireEvent.click(inspectBtn);

    await waitFor(() => {
      expect(screen.getByText('Execution Audit Detail')).toBeInTheDocument();
      expect(screen.getByText('Detailed focus hours breakdown')).toBeInTheDocument();
    });
  });

  it('renders SystemStatusPage with detailed diagnostic subsystem probes', async () => {
    render(
      <AuthProvider>
        <DemoProvider>
          <MemoryRouter>
            <SystemStatusPage />
          </MemoryRouter>
        </DemoProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('Infrastructure & System Status')).toBeInTheDocument();
      expect(screen.getByText('All Subsystems Operational')).toBeInTheDocument();
      expect(screen.getByText('FastAPI Server')).toBeInTheDocument();
      expect(screen.getByText('PostgreSQL Pool')).toBeInTheDocument();
      expect(screen.getByText('ML Models / LLM')).toBeInTheDocument();
    });
  });
});
