import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { AuthProvider } from '../context/AuthContext';
import { DemoProvider } from '../context/DemoContext';
import { UserOverviewPage } from '../pages/user/UserOverviewPage';
import { api, apiClient, ApiClientError } from '../services/api';
import type {
  TelemetryInsightsResponse,
  HistoryListResponse,
  UserProfile,
  AgentRunResponse,
} from '../types/api';

const makeUser = (overrides: Partial<UserProfile> = {}): UserProfile =>
  ({
    id: 'user-live-1',
    email: 'live.user@example.com',
    username: 'liveuser',
    display_name: 'Live User',
    role: 'user',
    is_active: true,
    created_at: '2026-04-01T00:00:00Z',
    ...overrides,
  }) as UserProfile;

const makeLiveInsights = (
  overrides: Partial<TelemetryInsightsResponse> = {},
): TelemetryInsightsResponse =>
  ({
    has_data: true,
    data_source: 'real_user_telemetry',
    records_analyzed: 7,
    total_available_records: 21,
    date_range: { start: '2026-04-08', end: '2026-04-14' },
    available_date_range: { start: '2026-03-25', end: '2026-04-14' },
    data_completeness: 0.94,
    summary: {
      productivity_score: 79.4,
      focus_duration_hours: 4.3,
      work_session_duration_hours: 7.6,
      sleep_hours: 7.1,
      screen_time_hours: 8.2,
      task_completion_rate: 0.84,
      interruption_count: 1.4,
      work_session_utilization: 0.78,
    },
    series: [
      {
        record_date: '2026-04-13',
        productivity_score: 78.0,
        focus_duration_hours: 4.1,
        work_session_duration_hours: 7.5,
        sleep_hours: 7.0,
        screen_time_hours: 8.1,
        task_completion_rate: 0.82,
        interruption_count: 1.5,
        deep_work_ratio: 0.55,
      },
      {
        record_date: '2026-04-14',
        productivity_score: 80.8,
        focus_duration_hours: 4.5,
        work_session_duration_hours: 7.7,
        sleep_hours: 7.2,
        screen_time_hours: 8.3,
        task_completion_rate: 0.86,
        interruption_count: 1.3,
        deep_work_ratio: 0.59,
      },
    ],
    baseline_comparison: [],
    feature_metrics: [
      {
        key: 'focus_duration_hours',
        label: 'Focus Duration',
        unit: 'h',
        period_mean: 4.3,
        baseline_mean: 4.0,
        observed_std: 0.45,
        sample_count: 7,
        signal_status: 'ABOVE_BASELINE',
      },
      {
        key: 'productivity_score',
        label: 'Productivity Score',
        unit: 'pts',
        period_mean: 79.4,
        baseline_mean: 75.0,
        observed_std: 4.2,
        sample_count: 7,
        signal_status: 'ABOVE_BASELINE',
      },
      {
        key: 'interruption_count',
        label: 'Interruptions',
        unit: '/day',
        period_mean: 1.4,
        baseline_mean: 1.8,
        observed_std: 0.3,
        sample_count: 7,
        signal_status: 'BELOW_BASELINE',
      },
    ],
    limitations: null,
    ...overrides,
  }) as unknown as TelemetryInsightsResponse;

const makeHistory = (items: HistoryListResponse['items'] = []): HistoryListResponse =>
  ({
    items,
    total: items.length,
    limit: 5,
    offset: 0,
  }) as HistoryListResponse;

function renderOverview() {
  return render(
    <MemoryRouter>
      <AuthProvider>
        <DemoProvider>
          <UserOverviewPage />
        </DemoProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe('UserOverviewPage — Milestone 2.4.2 Real Telemetry Integration', () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    sessionStorage.setItem('ai_twin_auth_token', 'test-jwt-token');
    vi.spyOn(apiClient, 'getCurrentUser').mockResolvedValue(makeUser());
    vi.spyOn(apiClient, 'getExecutionHistory').mockResolvedValue(
      makeHistory([
        {
          id: 'exec-1',
          user_goal: 'Evaluate focus consistency this week',
          status: 'COMPLETED',
          is_verified: true,
          verification_status: 'VERIFIED',
          execution_latency: 1.25,
          created_at: '2026-04-14T10:00:00Z',
          tools_called: ['get_behavioral_summary'],
        },
      ] as unknown as HistoryListResponse['items']),
    );
  });

  afterEach(() => {
    vi.restoreAllMocks();
    localStorage.clear();
    sessionStorage.clear();
  });

  it('renders authenticated real user telemetry without hardcoded or synthetic demo figures', async () => {
    const getInsightsSpy = vi
      .spyOn(apiClient, 'getTelemetryInsights')
      .mockResolvedValue(makeLiveInsights());

    renderOverview();

    await waitFor(() => {
      expect(getInsightsSpy).toHaveBeenCalledWith({ days: 14 });
    });

    expect(await screen.findByText('Live Account Data')).toBeInTheDocument();
    expect(
      screen.getByText(/Personal Behavioural Twin Active · real_user_telemetry/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/Last updated: 2026-04-14/i)).toBeInTheDocument();
    expect(screen.getByText(/Records: 7 in 14D \(21 total\)/i)).toBeInTheDocument();

    // Real backend metrics
    expect(screen.getAllByText('79.4 / 100').length).toBeGreaterThan(0);
    expect(screen.getByText('4.3 h/day')).toBeInTheDocument();
    expect(screen.getByText('7.6 h/day')).toBeInTheDocument();
    expect(screen.getByText('8.2 h/day')).toBeInTheDocument();
    expect(screen.getByText('84% tasks')).toBeInTheDocument();
    expect(screen.getByText('1.4 / day')).toBeInTheDocument();
    expect(screen.getByText(/Sleep: 7\.1h • Screen: 8\.2h/i)).toBeInTheDocument();
    expect(screen.getByText(/Focus std: ±0\.45h/i)).toBeInTheDocument();
    expect(screen.getByText('Above Baseline')).toBeInTheDocument();
    expect(screen.getByText(/\+4\.4 pts vs 30D/i)).toBeInTheDocument();
    expect(screen.getByText(/Evaluate focus consistency this week/i)).toBeInTheDocument();

    // Verify hardcoded legacy constants and synthetic persona names never appear
    expect(screen.queryByText(/88\.5/)).not.toBeInTheDocument();
    expect(screen.queryByText(/76\.8/)).not.toBeInTheDocument();
    expect(screen.queryByText(/\+4\.2%/)).not.toBeInTheDocument();
    expect(screen.queryByText(/-18%/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Balanced Work Pattern Scenario/i)).not.toBeInTheDocument();
  });

  it('re-fetches and updates metrics when changing the date range selector', async () => {
    const base = makeLiveInsights();
    const getInsightsSpy = vi
      .spyOn(apiClient, 'getTelemetryInsights')
      .mockImplementation(async (params) => {
        if (params?.days === 30) {
          return makeLiveInsights({
            records_analyzed: 21,
            total_available_records: 21,
            summary: {
              ...base.summary,
              productivity_score: 73.2,
              focus_duration_hours: 3.9,
            },
            feature_metrics: [
              {
                key: 'focus_duration_hours',
                label: 'Focus Duration',
                unit: 'h',
                period_mean: 3.9,
                baseline_mean: 3.9,
                observed_std: 0.5,
                sample_count: 21,
                signal_status: 'STABLE_VS_BASELINE',
              },
              {
                key: 'productivity_score',
                label: 'Productivity Score',
                unit: 'pts',
                period_mean: 73.2,
                baseline_mean: 73.2,
                observed_std: 3.8,
                sample_count: 21,
                signal_status: 'STABLE_VS_BASELINE',
              },
              {
                key: 'interruption_count',
                label: 'Interruptions',
                unit: '/day',
                period_mean: 1.6,
                baseline_mean: 1.6,
                observed_std: 0.4,
                sample_count: 21,
                signal_status: 'STABLE_VS_BASELINE',
              },
            ] as TelemetryInsightsResponse['feature_metrics'],
          });
        }
        return base;
      });

    renderOverview();

    expect((await screen.findAllByText('79.4 / 100')).length).toBeGreaterThan(0);
    expect(getInsightsSpy).toHaveBeenCalledWith({ days: 14 });

    fireEvent.click(screen.getByRole('button', { name: '30D' }));

    await waitFor(() => {
      expect(getInsightsSpy).toHaveBeenCalledWith({ days: 30 });
    });

    expect((await screen.findAllByText('73.2 / 100')).length).toBeGreaterThan(0);
    expect(screen.getByText(/Records: 21 in 30D \(21 total\)/i)).toBeInTheDocument();
    expect(screen.getByText('Routine Stable')).toBeInTheDocument();
    expect(screen.getAllByText('Full Window Shown').length).toBeGreaterThan(0);
  });

  it('renders an explicit empty state with no synthetic fallback when telemetry has no data', async () => {
    vi.spyOn(apiClient, 'getTelemetryInsights').mockResolvedValue(
      makeLiveInsights({
        has_data: false,
        data_source: 'insufficient_data',
        records_analyzed: 0,
        total_available_records: 0,
        available_date_range: null,
        summary: {
          productivity_score: null,
          focus_duration_hours: null,
          work_session_duration_hours: null,
          sleep_hours: null,
          screen_time_hours: null,
          task_completion_rate: null,
          interruption_count: null,
          work_session_utilization: null,
        } as unknown as TelemetryInsightsResponse['summary'],
        feature_metrics: [],
        series: [],
      }),
    );

    renderOverview();

    expect(await screen.findByText('No Persisted Behavioural Telemetry')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Refresh Overview/i })).toBeInTheDocument();
    expect(screen.queryByText(/Balanced Work Pattern Scenario/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/88\.5/)).not.toBeInTheDocument();
  });

  it('renders error alert on API failure and recovers on retry without falling back to demo data', async () => {
    const getInsightsSpy = vi
      .spyOn(apiClient, 'getTelemetryInsights')
      .mockRejectedValueOnce(new ApiClientError(503, 'Telemetry service unavailable'))
      .mockResolvedValueOnce(makeLiveInsights());

    renderOverview();

    expect(await screen.findByText('Unable to Load Personal Telemetry')).toBeInTheDocument();
    expect(screen.getByText(/Telemetry service unavailable/i)).toBeInTheDocument();
    expect(screen.queryByText(/Balanced Work Pattern Scenario/i)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Retry Request/i }));

    await waitFor(() => {
      expect(getInsightsSpy).toHaveBeenCalledTimes(2);
    });
    expect((await screen.findAllByText('79.4 / 100')).length).toBeGreaterThan(0);
  });

  it('handles insufficient or nullable metric fields safely without fabricating trends', async () => {
    vi.spyOn(apiClient, 'getTelemetryInsights').mockResolvedValue(
      makeLiveInsights({
        records_analyzed: 1,
        total_available_records: 1,
        summary: {
          productivity_score: 68.0,
          focus_duration_hours: 3.1,
          work_session_duration_hours: 6.2,
          sleep_hours: null,
          screen_time_hours: null,
          task_completion_rate: null,
          interruption_count: null,
          work_session_utilization: null,
        } as unknown as TelemetryInsightsResponse['summary'],
        feature_metrics: [
          {
            key: 'focus_duration_hours',
            label: 'Focus Duration',
            unit: 'h',
            period_mean: 3.1,
            baseline_mean: null,
            observed_std: null,
            sample_count: 1,
            signal_status: 'INSUFFICIENT_SAMPLES',
          },
          {
            key: 'productivity_score',
            label: 'Productivity Score',
            unit: 'pts',
            period_mean: 68.0,
            baseline_mean: null,
            observed_std: null,
            sample_count: 1,
            signal_status: 'INSUFFICIENT_SAMPLES',
          },
          {
            key: 'interruption_count',
            label: 'Interruptions',
            unit: '/day',
            period_mean: null,
            baseline_mean: null,
            observed_std: null,
            sample_count: 1,
            signal_status: 'INSUFFICIENT_SAMPLES',
          },
        ] as TelemetryInsightsResponse['feature_metrics'],
        series: [
          {
            record_date: '2026-04-14',
            productivity_score: 68.0,
            focus_duration_hours: 3.1,
            work_session_duration_hours: 6.2,
            sleep_hours: null,
            screen_time_hours: null,
            task_completion_rate: null,
            interruption_count: null,
            deep_work_ratio: null,
          },
        ] as unknown as TelemetryInsightsResponse['series'],
      }),
    );

    renderOverview();

    expect((await screen.findAllByText('68.0 / 100')).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Insufficient Samples/i).length).toBeGreaterThan(0);
    expect(screen.getByText('Insufficient Data')).toBeInTheDocument();
    expect(screen.getByText(/Focus std: N\/A \(n<2\)/i)).toBeInTheDocument();
    expect(screen.getByText('N/A tasks')).toBeInTheDocument();
  });

  it('binds baseline agent runs to authenticated session only without target_user_id and reloads when user changes', async () => {
    const getInsightsSpy = vi
      .spyOn(apiClient, 'getTelemetryInsights')
      .mockResolvedValue(makeLiveInsights());
    const runAgentSpy = vi.spyOn(api, 'runAgent').mockResolvedValue({
      summary: 'Baseline verified from real telemetry.',
      findings: [],
      recommendations: [],
      is_verified: true,
      verification_status: 'VERIFIED',
      data_source: 'real_user_telemetry',
    } as unknown as AgentRunResponse);

    const { unmount } = renderOverview();

    expect((await screen.findAllByText('79.4 / 100')).length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole('button', { name: /Run Baseline Analysis/i }));

    await waitFor(() => {
      expect(runAgentSpy).toHaveBeenCalledTimes(1);
    });
    const runArg = runAgentSpy.mock.calls[0][0] as unknown as Record<string, unknown>;
    expect(runArg).toHaveProperty('goal');
    expect(runArg).not.toHaveProperty('target_user_id');

    unmount();

    const base = makeLiveInsights();
    vi.spyOn(apiClient, 'getCurrentUser').mockResolvedValue(
      makeUser({ id: 'user-live-2', display_name: 'Second User', email: 'two@example.com' }),
    );
    getInsightsSpy.mockResolvedValueOnce(
      makeLiveInsights({
        summary: {
          ...base.summary,
          productivity_score: 91.5,
        },
      }),
    );

    renderOverview();
    expect((await screen.findAllByText('91.5 / 100')).length).toBeGreaterThan(0);
  });

  it('keeps explicit demo mode clearly separated and allows returning to live data', async () => {
    localStorage.setItem('cognitive_twin_demo_mode', 'true');
    const getInsightsSpy = vi
      .spyOn(apiClient, 'getTelemetryInsights')
      .mockResolvedValue(makeLiveInsights());

    renderOverview();

    expect(
      await screen.findByText(/Synthetic Demo Preview · Balanced Work Pattern Scenario/i),
    ).toBeInTheDocument();
    expect(screen.getByText('Synthetic Demo Mode')).toBeInTheDocument();
    expect(getInsightsSpy).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: /Use Live Data/i }));

    await waitFor(() => {
      expect(getInsightsSpy).toHaveBeenCalledWith({ days: 14 });
    });
    expect(await screen.findByText('Live Account Data')).toBeInTheDocument();
    expect(screen.getAllByText('79.4 / 100').length).toBeGreaterThan(0);
  });
});
