import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { AuthProvider } from '../context/AuthContext';
import { api, ApiClientError } from '../services/api';
import { AdminOverviewPage } from '../pages/admin/AdminOverviewPage';
import { AdminHealthPage } from '../pages/admin/AdminHealthPage';
import { AdminUsersPage } from '../pages/admin/AdminUsersPage';
import { AdminAuditPage } from '../pages/admin/AdminAuditPage';
import { AdminAnalyticsPage } from '../pages/admin/AdminAnalyticsPage';
import { AdminSecurityPage } from '../pages/admin/AdminSecurityPage';
import { AdminConfigurationPage } from '../pages/admin/AdminConfigurationPage';

describe('Admin Console Data Integrity & Truthfulness', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
    window.localStorage.clear();
  });

  it('AdminOverviewPage shows N/A instead of fabricated 100% or 0.8ms fallbacks', async () => {
    vi.spyOn(api, 'getAdminOverview').mockResolvedValue({
      total_users: 4,
      active_users: 3,
      inactive_users: 1,
      total_executions: 0,
      completed_executions: 0,
      failed_executions: 0,
      success_rate_percent: null,
      database_status: 'ready',
      database_latency_ms: null,
      ml_models_status: 'degraded',
      ml_models_initialized: false,
      recent_executions: [],
    });

    render(
      <MemoryRouter>
        <AdminOverviewPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText('Operational Overview')).toBeInTheDocument();
    });

    expect(screen.getAllByText('N/A').length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText(/degraded/i)).toBeInTheDocument();
    expect(screen.queryByText('100%')).not.toBeInTheDocument();
    expect(screen.queryByText('0.8ms')).not.toBeInTheDocument();
  });

  it('AdminHealthPage reports unconfigured Gemini key and SQLite runtime truthfully', async () => {
    vi.spyOn(api, 'getHealth').mockResolvedValue({
      status: 'ok',
      environment: 'production',
      version: '0.2.5',
    });
    vi.spyOn(api, 'getReadiness').mockResolvedValue({
      status: 'unready',
      environment: 'production',
      version: '0.2.5',
      components: {
        database: { status: 'unreachable', latency_ms: null, message: 'down' },
        ml_pipeline: { status: 'unavailable', latency_ms: 1.1, message: 'import error' },
      },
    });
    vi.spyOn(api, 'getAdminSystem').mockResolvedValue({
      status: 'unhealthy',
      environment: 'production',
      version: '0.2.5',
      database: {
        status: 'unreachable',
        dialect: 'SQLite',
        database_name: ':memory:',
        pool_size: null,
        checked_in: null,
        checked_out: null,
        overflow: null,
        latency_ms: null,
      },
      cognitive_engine: {
        status: 'unavailable',
        default_mode: 'mock',
        gemini_key_configured: false,
        gemini_model_name: 'gemini-2.5-flash',
        models_initialized: false,
      },
    });

    render(
      <MemoryRouter>
        <AdminHealthPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText('SQLite')).toBeInTheDocument();
    });

    expect(screen.getByText(':memory:')).toBeInTheDocument();
    expect(screen.getByText('No (Not Configured)')).toBeInTheDocument();
    expect(screen.getAllByText('Unavailable').length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText('Yes (Server-Side)')).not.toBeInTheDocument();
    expect(screen.queryByText('postgresql+psycopg')).not.toBeInTheDocument();
    expect(screen.queryByText('0.8ms')).not.toBeInTheDocument();
  });

  it('AdminUsersPage displays actual inactive status, null email wording, and forwards filters to backend', async () => {
    const user = userEvent.setup();
    const getUsersSpy = vi.spyOn(api, 'getAdminUsers').mockResolvedValue({
      total: 1,
      limit: 25,
      offset: 0,
      items: [
        {
          id: 'u_inactive',
          username: 'bob_ops',
          display_name: 'Bob Ops',
          email: null,
          role: 'user',
          is_active: false,
          execution_count: 3,
          created_at: '2026-11-28T10:00:00Z',
        },
      ],
    });

    render(
      <MemoryRouter>
        <AdminUsersPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText('Bob Ops')).toBeInTheDocument();
    });

    expect(screen.getByText('Inactive')).toBeInTheDocument();
    expect(screen.getByText('Not provided')).toBeInTheDocument();
    expect(screen.queryByText(/synthetic/i)).not.toBeInTheDocument();

    const roleSelect = screen.getByLabelText('Filter by role');
    await user.selectOptions(roleSelect, 'admin');

    await waitFor(() => {
      expect(getUsersSpy).toHaveBeenLastCalledWith(25, 0, undefined, {
        search: '',
        role: 'admin',
      });
    });
  });

  it('AdminAuditPage passes status and date filters to backend and displays verification state', async () => {
    const user = userEvent.setup();
    const getAuditSpy = vi.spyOn(api, 'getAdminAudit').mockResolvedValue({
      total: 1,
      limit: 20,
      offset: 0,
      items: [
        {
          id: 'run_1',
          request_id: 'req_xyz',
          user_id: 'u_1',
          status: 'PARTIAL',
          user_goal: 'Audit partial drift check',
          provider: 'mock',
          model: 'mock-v1',
          execution_mode: 'mock',
          execution_latency: 0.42,
          findings_count: 1,
          recommendations_count: 0,
          simulation_performed: false,
          verification_passed: false,
          created_at: '2026-11-28T10:00:00Z',
        },
      ],
    });

    render(
      <MemoryRouter>
        <AdminAuditPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText('Audit partial drift check')).toBeInTheDocument();
    });

    await user.click(screen.getByText('Audit partial drift check'));
    expect(screen.getByText('Unverified')).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText('Filter by execution status'), 'PARTIAL');
    await waitFor(() => {
      expect(getAuditSpy).toHaveBeenLastCalledWith(20, 0, undefined, {
        status: 'PARTIAL',
        search: '',
        start_date: undefined,
        end_date: undefined,
      });
    });
  });

  it('AdminAnalyticsPage renders N/A when empty and triggers backend day-window filters', async () => {
    const user = userEvent.setup();
    const analyticsSpy = vi.spyOn(api, 'getAdminAnalytics').mockResolvedValue({
      total_executions: 0,
      completed_executions: 0,
      partial_executions: 0,
      failed_executions: 0,
      success_rate_percent: null,
      avg_latency_ms: null,
      p50_latency_ms: null,
      p95_latency_ms: null,
      provider_distribution: {},
      tool_usage: {},
      execution_timeline: [],
      benchmark_baseline_productivity: null,
      benchmark_baseline_focus_hours: null,
      telemetry_records_count: 0,
      days_filter: null,
    });

    render(
      <AuthProvider>
        <MemoryRouter>
          <AdminAnalyticsPage />
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(analyticsSpy).toHaveBeenCalledTimes(1);
    });

    expect(screen.getAllByText('N/A').length).toBeGreaterThanOrEqual(3);
    expect(screen.getAllByText('N/A (No telemetry)').length).toBe(2);
    expect(screen.queryByText(/72\.4/)).not.toBeInTheDocument();
    expect(screen.queryByText(/5\.2 hrs/)).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: '7D' }));
    await waitFor(() => {
      expect(analyticsSpy.mock.calls.at(-1)?.[1]).toEqual({ days: 7 });
    });
  });

  it('AdminSecurityPage displays stateless JWT session honesty and inactive event status', async () => {
    vi.spyOn(api, 'getAdminSecurity').mockResolvedValue({
      total_registered_users: 5,
      admin_accounts_count: 1,
      regular_accounts_count: 4,
      active_accounts_count: 4,
      active_sessions_count: null,
      session_tracking_mode: 'stateless_jwt',
      revoked_tokens_count: 2,
      security_posture: {
        token_signing: 'HS256 JWT bearer',
      },
      recent_access_events: [
        {
          event_type: 'ACCOUNT_CREATED',
          actor: 'disabled@example.com',
          role: 'user',
          status: 'INACTIVE',
          timestamp: '2026-11-28T09:00:00Z',
          description: "User account created with role 'user'",
        },
      ],
    });

    render(
      <AuthProvider>
        <MemoryRouter>
          <AdminSecurityPage />
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('disabled@example.com')).toBeInTheDocument();
    });

    expect(screen.getByText(/Sessions: Unavailable \(Stateless JWT\)/)).toBeInTheDocument();
    expect(screen.getByText(/2 revoked/)).toBeInTheDocument();
    expect(screen.getByText('INACTIVE')).toBeInTheDocument();
  });

  it('AdminConfigurationPage renders unavailable cleanly on error and never falls back to fake migration IDs', async () => {
    vi.spyOn(api, 'getAdminConfiguration').mockRejectedValue(
      new ApiClientError(503, 'Configuration endpoint unavailable')
    );

    render(
      <AuthProvider>
        <MemoryRouter>
          <AdminConfigurationPage />
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('Configuration endpoint unavailable')).toBeInTheDocument();
    });

    expect(screen.queryByText('002_add_auth_and_roles')).not.toBeInTheDocument();
    expect(screen.queryByText('PostgreSQL via psycopg')).not.toBeInTheDocument();
    expect(screen.queryByText('gemini-2.5-flash')).not.toBeInTheDocument();
    expect(screen.getAllByText('Unavailable').length).toBeGreaterThanOrEqual(5);
  });

  it('AdminAnalyticsPage renders evaluated ML regression, LSTM, K-Means silhouette, drift, and dataset split metrics', async () => {
    vi.spyOn(api, 'getAdminAnalytics').mockResolvedValue({
      total_executions: 7,
      completed_executions: 7,
      failed_executions: 0,
      success_rate_percent: 100,
      avg_latency_ms: 820,
      p50_latency_ms: 780,
      p95_latency_ms: 1120,
      provider_distribution: { gemini: 7 },
      tool_usage: { insights: 7 },
      execution_timeline: [{ date: '2026-12-04', executions: 7 }],
      telemetry_records_count: 67,
      user_reported_records_count: 2,
      synthetic_demo_records_count: 65,
      active_checkin_users_count: 1,
      simulation_executions_count: 2,
      fallback_executions_count: 0,
      benchmark_baseline_productivity: 74.5,
      benchmark_baseline_focus_hours: 4.4,
      ml_evaluation: {
        available: true,
        dataset: {
          total_rows: 4500,
          total_columns: 15,
          n_users: 50,
          n_days: 90,
          split_strategy: 'chronological_by_date',
          date_overlap_detected: false,
          regression_feature_count: 19,
          sequence_feature_count: 20,
          regression_features: ['sleep_hours', 'focus_duration_hours', 'interruption_count'],
          train: { row_count: 3150, user_count: 50, min_date: '2026-01-01', max_date: '2026-03-04', unique_dates: 63 },
          validation: { row_count: 650, user_count: 50, min_date: '2026-03-05', max_date: '2026-03-17', unique_dates: 13 },
          test: { row_count: 700, user_count: 50, min_date: '2026-03-18', max_date: '2026-03-31', unique_dates: 14 },
        },
        regression: {
          selected_model: 'Linear Regression',
          test_metrics: { mae: 5.6454, rmse: 6.9648, r2: 0.5862, sample_count: 700 },
          candidates: [
            {
              model_name: 'Linear Regression',
              model_type: 'LinearRegression',
              val_metrics: { mae: 5.869, rmse: 7.3686, r2: 0.5633, sample_count: 650 },
              test_metrics: { mae: 5.6454, rmse: 6.9648, r2: 0.5862, sample_count: 700 },
            },
          ],
        },
        temporal_lstm: {
          selected_model: 'LSTM (Lookback=14d)',
          test_metrics: { mae: 8.0436, rmse: 10.117, r2: 0.1269, sample_count: 700 },
          candidates: [
            {
              key: 'lstm_l14',
              name: 'LSTM (Lookback=14d)',
              val_metrics: { mae: 8.439, rmse: 10.5225, r2: 0.1094, sample_count: 650 },
              test_metrics: { mae: 8.0436, rmse: 10.117, r2: 0.1269, sample_count: 700 },
            },
          ],
        },
        clustering: {
          daily: {
            metric_optimal_k2: { silhouette_score: 0.1942, davies_bouldin_score: 1.7928, stability_mean_ari: 0.9966, saved_model: 'daily_kmeans_k2.joblib' },
            candidate_k_evaluations: [{ k: 2, silhouette: 0.1942, davies_bouldin: 1.7928, calinski_harabasz: 1243.56, inertia: 35253.51 }],
          },
          user_level: {
            primary_selected_k2: { silhouette_score: 0.2997, davies_bouldin_score: 1.2057, stability_mean_ari: 1.0, saved_model: 'user_kmeans_k2.joblib' },
          },
        },
        drift: {
          scenarios_evaluated: {
            stable_control: { evaluation_date: '2026-03-16', valid_tests: 600, false_alarms: 21, false_alarm_rate: 0.035 },
            focus_drop: { evaluation_date: '2026-03-10', target_feature: 'focus_duration_hours', detection_count: 30, detection_rate_sensitivity: 0.6, unrelated_features_fpr: 0.166 },
          },
        },
      },
    });

    render(
      <AuthProvider>
        <MemoryRouter>
          <AdminAnalyticsPage />
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/Evaluated ML Pipeline & Cohort Validation Metrics/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/4,500 rows · 50 users × 90 days/i)).toBeInTheDocument();
    expect(screen.getByText(/3,150 rows/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Linear Regression/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/LSTM \(Lookback=14d\)/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/Silhouette: 0\.2997/i)).toBeInTheDocument();
    expect(screen.getByText(/Stable Control False Alarm Rate/i)).toBeInTheDocument();
  });
});
