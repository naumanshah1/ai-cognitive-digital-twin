import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { BehaviouralInsightsPage } from '../pages/BehaviouralInsightsPage';
import { AuthProvider } from '../context/AuthContext';
import { DemoProvider } from '../context/DemoContext';
import { apiClient, ApiClientError } from '../services/api';
import type { TelemetryInsightsResponse } from '../types/api';

const makeInsightsPayload = (overrides: Partial<TelemetryInsightsResponse> = {}): TelemetryInsightsResponse => ({
  user_id: 'usr_real_01',
  has_data: true,
  data_source: 'real_user_telemetry',
  window_days_requested: 14,
  records_analyzed: 10,
  total_available_records: 20,
  date_range: { start: '2026-05-11', end: '2026-05-20' },
  available_date_range: { start: '2026-05-01', end: '2026-05-20' },
  data_completeness: 0.714,
  summary: {
    focus_duration_hours: 6.4,
    work_session_duration_hours: 7.8,
    sleep_hours: 7.3,
    screen_time_hours: 8.1,
    interruption_count: 2.2,
    inactivity_duration_hours: 1.4,
    task_completion_rate: 0.88,
    work_session_utilization: 0.82,
    productivity_score: 84.5,
    mood_score: 4.1,
    perceived_stress: 2.0,
    sleep_quality: 4.2,
  },
  series: [
    {
      record_date: '2026-05-19',
      sleep_hours: 7.4,
      sleep_quality: 4,
      focus_duration_hours: 6.2,
      screen_time_hours: 8.0,
      tasks_planned: 6,
      tasks_completed: 5,
      work_session_duration_hours: 7.5,
      inactivity_duration_hours: 1.3,
      interruption_count: 2,
      mood_score: 4,
      perceived_stress: 2,
      productivity_score: 83.0,
      task_completion_rate: 0.8333,
      work_session_utilization: 0.8267,
      inactivity_ratio: 0.1733,
    },
    {
      record_date: '2026-05-20',
      sleep_hours: 7.2,
      sleep_quality: 4,
      focus_duration_hours: 6.6,
      screen_time_hours: 8.2,
      tasks_planned: 6,
      tasks_completed: 6,
      work_session_duration_hours: 8.1,
      inactivity_duration_hours: 1.5,
      interruption_count: 2,
      mood_score: 4,
      perceived_stress: 2,
      productivity_score: 86.0,
      task_completion_rate: 1.0,
      work_session_utilization: 0.8148,
      inactivity_ratio: 0.1852,
    },
  ],
  baseline_comparison: [
    { metric: 'Focus Duration (h)', unit: 'hours/day', baseline: 5.8, recent: 6.4 },
    { metric: 'Work Session (h)', unit: 'hours/day', baseline: 7.4, recent: 7.8 },
    { metric: 'Sleep Recovery (h)', unit: 'hours/day', baseline: 7.1, recent: 7.3 },
    { metric: 'Screen Exposure (h)', unit: 'hours/day', baseline: 8.0, recent: 8.1 },
  ],
  feature_metrics: [
    {
      key: 'focus_duration_hours',
      label: 'Daily Focus Duration',
      baseline_mean: 5.8,
      period_mean: 6.4,
      observed_std: 0.28,
      unit: 'hours/day',
      signal_status: 'ABOVE_BASELINE',
      sample_count: 10,
    },
    {
      key: 'sleep_hours',
      label: 'Nocturnal Sleep Recovery',
      baseline_mean: 7.1,
      period_mean: 7.3,
      observed_std: 0.14,
      unit: 'hours/day',
      signal_status: 'STABLE_VS_BASELINE',
      sample_count: 10,
    },
  ],
  empirical_findings: [
    'Analyzed 10 persisted observation(s) from 2026-05-11 to 2026-05-20 (71.4% coverage of 14-day window).',
    'Daily focus duration averaged 6.40 hours across 7.80 hours of recorded work sessions (82.0% session utilization).',
  ],
  limitations:
    'Descriptive analytics computed strictly from your persisted behavioural telemetry records; findings are observational and non-clinical.',
  ...overrides,
});

describe('BehaviouralInsightsPage Real-User Integration Tests', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    localStorage.clear();
    sessionStorage.clear();
    sessionStorage.setItem('ai_twin_auth_token', 'jwt-real-user-alpha');

    vi.spyOn(apiClient, 'getCurrentUser').mockResolvedValue({
      id: 'usr_real_01',
      username: 'alice_real',
      email: 'alice@example.com',
      display_name: 'Alice Real',
      role: 'user',
      is_active: true,
      created_at: new Date().toISOString(),
      roles: ['user'],
      authorized_scopes: ['usr_real_01'],
    });
  });

  afterEach(() => {
    localStorage.clear();
    sessionStorage.clear();
  });

  it('fetches and renders real persisted backend values with explicit real_user_telemetry provenance and no demo fallback', async () => {
    const spyInsights = vi.spyOn(apiClient, 'getTelemetryInsights').mockResolvedValue(makeInsightsPayload());

    render(
      <AuthProvider>
        <DemoProvider>
          <MemoryRouter>
            <BehaviouralInsightsPage />
          </MemoryRouter>
        </DemoProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(spyInsights).toHaveBeenCalledWith({ days: 14 });
      expect(screen.getByText('Alice Real')).toBeInTheDocument();
      expect(screen.getByText(/Live Account Telemetry · real_user_telemetry/i)).toBeInTheDocument();
      expect(screen.getByText('6.4')).toBeInTheDocument();
      expect(screen.getByText('84.5')).toBeInTheDocument();
      expect(screen.getByText('±0.28')).toBeInTheDocument();
      expect(screen.getByText('ABOVE BASELINE')).toBeInTheDocument();
    });

    // Must never leak synthetic DemoContext fixtures or hardcoded fake metrics
    expect(screen.queryByText(/Balanced Work Pattern Scenario/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/±0\.62/)).not.toBeInTheDocument();
    expect(screen.queryByText(/312ms/i)).not.toBeInTheDocument();
  });

  it('displays explicit EmptyState and never substitutes synthetic fixtures when user has no telemetry', async () => {
    vi.spyOn(apiClient, 'getTelemetryInsights').mockResolvedValue(
      makeInsightsPayload({
        has_data: false,
        data_source: 'unknown',
        records_analyzed: 0,
        total_available_records: 0,
        date_range: null,
        available_date_range: null,
        data_completeness: 0,
        summary: null,
        series: [],
        baseline_comparison: [],
        feature_metrics: [],
        empirical_findings: [],
        limitations: 'No persisted behavioural telemetry records were found for this account.',
      })
    );

    render(
      <AuthProvider>
        <DemoProvider>
          <MemoryRouter>
            <BehaviouralInsightsPage />
          </MemoryRouter>
        </DemoProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('No Persisted Behavioural Telemetry')).toBeInTheDocument();
      expect(screen.getByText(/No persisted behavioural telemetry records were found/i)).toBeInTheDocument();
    });

    expect(screen.queryByText(/Balanced Work Pattern Scenario/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Deep Focus Optimizer/i)).not.toBeInTheDocument();
  });

  it('displays ErrorAlert with retry and zero synthetic fallback on API failure', async () => {
    const spyInsights = vi
      .spyOn(apiClient, 'getTelemetryInsights')
      .mockRejectedValueOnce(new ApiClientError(503, 'Telemetry service temporarily unavailable', 'HTTP_503'))
      .mockResolvedValueOnce(makeInsightsPayload());

    render(
      <AuthProvider>
        <DemoProvider>
          <MemoryRouter>
            <BehaviouralInsightsPage />
          </MemoryRouter>
        </DemoProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('Unable to Load Behavioural Telemetry')).toBeInTheDocument();
      expect(screen.getByText(/Telemetry service temporarily unavailable/i)).toBeInTheDocument();
    });

    expect(screen.queryByText(/Balanced Work Pattern Scenario/i)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /retry request/i }));

    await waitFor(() => {
      expect(spyInsights).toHaveBeenCalledTimes(2);
      expect(screen.getByText('6.4')).toBeInTheDocument();
    });
  });

  it('updates queried period and displayed metrics when switching date ranges and custom dates', async () => {
    const spyInsights = vi
      .spyOn(apiClient, 'getTelemetryInsights')
      .mockResolvedValueOnce(makeInsightsPayload({ window_days_requested: 14 }))
      .mockResolvedValueOnce(
        makeInsightsPayload({
          window_days_requested: 30,
          records_analyzed: 20,
          date_range: { start: '2026-05-01', end: '2026-05-20' },
          summary: {
            ...makeInsightsPayload().summary!,
            focus_duration_hours: 4.9,
          },
        })
      )
      .mockResolvedValueOnce(
        makeInsightsPayload({
          window_days_requested: 10,
          records_analyzed: 10,
          date_range: { start: '2026-05-01', end: '2026-05-10' },
          summary: {
            ...makeInsightsPayload().summary!,
            focus_duration_hours: 3.1,
          },
        })
      );

    render(
      <AuthProvider>
        <DemoProvider>
          <MemoryRouter>
            <BehaviouralInsightsPage />
          </MemoryRouter>
        </DemoProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('6.4')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: '30D' }));

    await waitFor(() => {
      expect(spyInsights).toHaveBeenCalledWith({ days: 30 });
      expect(screen.getByText('4.9')).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText('Start Date'), { target: { value: '2026-05-01' } });
    fireEvent.change(screen.getByLabelText('End Date'), { target: { value: '2026-05-10' } });
    fireEvent.click(screen.getByRole('button', { name: /apply range/i }));

    await waitFor(() => {
      expect(spyInsights).toHaveBeenCalledWith({ start_date: '2026-05-01', end_date: '2026-05-10' });
      expect(screen.getByText('3.1')).toBeInTheDocument();
    });
  });

  it('derives agent execution identity from authenticated session without client target_user_id and keeps explicit demo mode separated', async () => {
    vi.spyOn(apiClient, 'getTelemetryInsights').mockResolvedValue(makeInsightsPayload());
    const spyRunAgent = vi.spyOn(apiClient, 'runAgent').mockResolvedValue({
      request_id: 'REQ-LIVE-1',
      user_id: 'usr_real_01',
      status: 'COMPLETED',
      execution_mode: 'deterministic',
      provider: 'mock',
      model: 'mock',
      execution_latency: 0.21,
      summary: 'Real telemetry summary completed for usr_real_01.',
      findings: ['Focus averaged 6.4h from persisted telemetry.'],
      recommendations: [],
      verification: { is_verified: true, unsupported_claims: [], disclosed_limitations: [] },
      data_source: 'real_user_telemetry',
      execution_trace_summary: [],
      disclaimer: 'Non-clinical twin output.',
    });

    const { unmount } = render(
      <AuthProvider>
        <DemoProvider>
          <MemoryRouter>
            <BehaviouralInsightsPage />
          </MemoryRouter>
        </DemoProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('Alice Real')).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /formulate custom analytical inquiry/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /formulate custom analytical inquiry/i }));
    fireEvent.click(screen.getByRole('button', { name: /execute agent inquiry/i }));

    await waitFor(() => {
      expect(spyRunAgent).toHaveBeenCalledTimes(1);
      // target_user_id must NOT be passed from the client in live user mode
      expect(spyRunAgent).toHaveBeenCalledWith({
        goal: expect.any(String),
      });
      expect(screen.getByText(/Latency: 210ms/i)).toBeInTheDocument();
      expect(screen.getByText(/Real telemetry summary completed for usr_real_01/i)).toBeInTheDocument();
    });

    unmount();

    // User isolation: signing in as a second real user fetches strictly that user's insights
    sessionStorage.setItem('ai_twin_auth_token', 'jwt-real-user-beta');
    vi.spyOn(apiClient, 'getCurrentUser').mockResolvedValue({
      id: 'usr_real_02',
      username: 'bob_real',
      email: 'bob@example.com',
      display_name: 'Bob Real',
      role: 'user',
      is_active: true,
      created_at: new Date().toISOString(),
      roles: ['user'],
      authorized_scopes: ['usr_real_02'],
    });
    vi.spyOn(apiClient, 'getTelemetryInsights').mockResolvedValue(
      makeInsightsPayload({
        user_id: 'usr_real_02',
        summary: {
          ...makeInsightsPayload().summary!,
          focus_duration_hours: 2.7,
        },
      })
    );

    render(
      <AuthProvider>
        <DemoProvider>
          <MemoryRouter>
            <BehaviouralInsightsPage />
          </MemoryRouter>
        </DemoProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('Bob Real')).toBeInTheDocument();
      expect(screen.getByText('2.7')).toBeInTheDocument();
      expect(screen.queryByText('Alice Real')).not.toBeInTheDocument();
    });
  });

  it('keeps explicit demo mode separated and allows switching back to live telemetry', async () => {
    localStorage.setItem('cognitive_twin_demo_mode', 'true');
    const spyInsights = vi.spyOn(apiClient, 'getTelemetryInsights').mockResolvedValue(makeInsightsPayload());

    render(
      <AuthProvider>
        <DemoProvider>
          <MemoryRouter>
            <BehaviouralInsightsPage />
          </MemoryRouter>
        </DemoProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/Balanced Work Pattern Scenario \(Synthetic Demo\)/i)).toBeInTheDocument();
    });
    expect(spyInsights).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: /use live data/i }));

    await waitFor(() => {
      expect(spyInsights).toHaveBeenCalledWith({ days: 14 });
      expect(screen.getByText(/Live Account Telemetry · real_user_telemetry/i)).toBeInTheDocument();
    });
  });
});
