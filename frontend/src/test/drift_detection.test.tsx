import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { AuthProvider } from '../context/AuthContext';
import { DemoProvider } from '../context/DemoContext';
import { DriftDetectionPage } from '../pages/DriftDetectionPage';
import { apiClient, ApiClientError } from '../services/api';
import type { TelemetryDriftResponse, UserProfile } from '../types/api';

const makeUser = (overrides: Partial<UserProfile> = {}): UserProfile =>
  ({
    id: 'user-drift-1',
    username: 'driftuser',
    display_name: 'Drift User',
    is_active: true,
    created_at: '2026-04-01T00:00:00Z',
    roles: ['user'],
    authorized_scopes: ['user-drift-1'],
    ...overrides,
  }) as UserProfile;

const BASE_METHODOLOGY: TelemetryDriftResponse['methodology'] = {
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
};

const makeDriftResponse = (
  overrides: Partial<TelemetryDriftResponse> = {},
): TelemetryDriftResponse => ({
  user_id: 'user-drift-1',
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
  overall_status: 'strong_drift',
  evaluated_features_count: 2,
  drifted_features_count: 1,
  strong_drift_features: ['focus_duration_hours'],
  tentative_drift_features: [],
  insufficient_data_features: [],
  methodology: BASE_METHODOLOGY,
  feature_results: [
    {
      feature: 'focus_duration_hours',
      label: 'Focus Duration',
      unit: 'hours/day',
      status: 'strong_drift',
      direction: 'decrease',
      reference_summary: { count: 14, mean: 5.1, std: 0.3, median: 5.1 },
      comparison_summary: { count: 7, mean: 2.1, std: 0.4, median: 2.0 },
      mean_difference: -3.0,
      median_difference: -3.1,
      change_pct: -58.8,
      cohens_d: -3.42,
      wasserstein_distance: 3.0,
      psi: 1.85,
      p_value_raw: 0.0002,
      p_value_adjusted: 0.0004,
      is_statistically_significant: true,
      is_practically_meaningful: true,
      rationale: "Strong drift detected: statistically significant shift (p_adj = 0.0004, Cohen's d = -3.42).",
    },
    {
      feature: 'sleep_hours',
      label: 'Sleep Duration',
      unit: 'hours/night',
      status: 'no_drift',
      direction: 'stable',
      reference_summary: { count: 14, mean: 7.4, std: 0.25, median: 7.4 },
      comparison_summary: { count: 7, mean: 7.35, std: 0.3, median: 7.3 },
      mean_difference: -0.05,
      median_difference: -0.1,
      change_pct: -0.7,
      cohens_d: -0.18,
      wasserstein_distance: 0.1,
      psi: 0.03,
      p_value_raw: 0.72,
      p_value_adjusted: 0.72,
      is_statistically_significant: false,
      is_practically_meaningful: false,
      rationale: 'No drift detected: sleep duration remains stable.',
    },
  ],
  longitudinal_windows: [
    {
      window_start: '2026-05-01',
      window_end: '2026-05-14',
      label: '05-01..05-14',
      sample_count: 14,
      avg_focus_hours: 5.1,
      avg_productivity_score: 82.0,
      productivity_std: 3.5,
      mean_completion_rate: 0.85,
    },
    {
      window_start: '2026-05-15',
      window_end: '2026-05-21',
      label: '05-15..05-21',
      sample_count: 7,
      avg_focus_hours: 2.1,
      avg_productivity_score: 58.0,
      productivity_std: 4.1,
      mean_completion_rate: 0.61,
    },
  ],
  summary_narrative: 'Strong behavioural drift observed in 1 feature(s): focus_duration_hours.',
  limitations:
    'Distribution comparisons use non-parametric two-sided Mann-Whitney U tests with Benjamini-Hochberg FDR correction.',
  ...overrides,
});

function renderDrift() {
  return render(
    <MemoryRouter>
      <AuthProvider>
        <DemoProvider>
          <DriftDetectionPage />
        </DemoProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe('DriftDetectionPage — Milestone 2.4.3 Real-User Drift Integration', () => {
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

  it('renders real-user drift results, accurate Mann-Whitney U / BH-FDR / Cohen d / PSI evidence, and zero KS mentions', async () => {
    const spy = vi.spyOn(apiClient, 'getTelemetryDrift').mockResolvedValue(makeDriftResponse());

    renderDrift();

    await waitFor(() => {
      expect(spy).toHaveBeenCalledWith({ reference_days: 14, comparison_days: 7 });
    });

    expect(await screen.findByText('Strong Work Pattern Drift Detected')).toBeInTheDocument();
    expect(
      screen.getByText(/Real-User Longitudinal Drift Analysis · real_user_telemetry/i),
    ).toBeInTheDocument();
    expect(screen.getByText('1 of 2')).toBeInTheDocument();
    expect(screen.getByText('14 Ref / 7 Rec')).toBeInTheDocument();
    expect(screen.getAllByText('Focus Duration').length).toBeGreaterThan(0);
    expect(screen.getByText('-3.42')).toBeInTheDocument();
    expect(screen.getAllByText('1.850').length).toBeGreaterThan(0);
    expect(screen.getAllByText('< 0.001').length).toBeGreaterThan(0);

    // Accurate methodology copy, never KS test
    expect(screen.getAllByText(/Mann-Whitney U/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Benjamini-Hochberg/i).length).toBeGreaterThan(0);
    expect(screen.queryByText(/Kolmogorov-Smirnov/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/KS Stat/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Balanced Work Pattern Scenario/i)).not.toBeInTheDocument();
  });

  it('distinguishes no_drift cleanly from insufficient_data', async () => {
    vi.spyOn(apiClient, 'getTelemetryDrift').mockResolvedValue(
      makeDriftResponse({
        overall_status: 'no_drift',
        drifted_features_count: 0,
        strong_drift_features: [],
        summary_narrative: 'No behavioural drift detected across 1 monitored feature.',
        feature_results: [
          {
            feature: 'focus_duration_hours',
            label: 'Focus Duration',
            unit: 'hours/day',
            status: 'no_drift',
            direction: 'stable',
            reference_summary: { count: 14, mean: 4.9, std: 0.25, median: 4.9 },
            comparison_summary: { count: 7, mean: 4.85, std: 0.3, median: 4.8 },
            mean_difference: -0.05,
            median_difference: -0.1,
            change_pct: -1.0,
            cohens_d: -0.18,
            wasserstein_distance: 0.09,
            psi: 0.02,
            p_value_raw: 0.68,
            p_value_adjusted: 0.68,
            is_statistically_significant: false,
            is_practically_meaningful: false,
            rationale: 'No drift detected: distribution metrics are stable.',
          },
        ],
      }),
    );

    renderDrift();

    expect(await screen.findByText('No Behavioural Drift Detected')).toBeInTheDocument();
    expect(screen.getAllByText('No Drift Detected').length).toBeGreaterThan(0);
    expect(screen.queryByText('Insufficient Historical Data for Drift Comparison')).not.toBeInTheDocument();
  });

  it('explains insufficient historical data without fabricating p-values or effect sizes', async () => {
    vi.spyOn(apiClient, 'getTelemetryDrift').mockResolvedValue(
      makeDriftResponse({
        has_data: true,
        overall_status: 'insufficient_data',
        total_available_records: 5,
        reference_sample_count: 0,
        comparison_sample_count: 5,
        drifted_features_count: 0,
        strong_drift_features: [],
        insufficient_data_features: ['focus_duration_hours'],
        longitudinal_windows: [],
        summary_narrative:
          'Insufficient historical data for reliable drift comparison: found 0 observation(s) in the reference window and 5 in the comparison window.',
        feature_results: [
          {
            feature: 'focus_duration_hours',
            label: 'Focus Duration',
            unit: 'hours/day',
            status: 'insufficient_data',
            direction: 'stable',
            reference_summary: null,
            comparison_summary: { count: 5, mean: 4.8, std: 0.2, median: 4.8 },
            mean_difference: null,
            median_difference: null,
            change_pct: null,
            cohens_d: null,
            wasserstein_distance: null,
            psi: null,
            p_value_raw: null,
            p_value_adjusted: null,
            is_statistically_significant: false,
            is_practically_meaningful: false,
            rationale: 'Insufficient non-null observations (Reference: 0/7, Comparison: 5/4).',
          },
        ],
      }),
    );

    renderDrift();

    expect(await screen.findByText('Insufficient Historical Data for Drift Comparison')).toBeInTheDocument();
    expect(screen.getByText('Minimum Sample Requirements Not Yet Met')).toBeInTheDocument();
    expect(screen.getByText('Pending Samples')).toBeInTheDocument();
    expect(screen.getAllByText('Insufficient Data').length).toBeGreaterThan(0);
    expect(screen.getAllByText('N/A').length).toBeGreaterThan(0);
  });

  it('shows empty telemetry state with zero synthetic fallback when user has no records', async () => {
    vi.spyOn(apiClient, 'getTelemetryDrift').mockResolvedValue(
      makeDriftResponse({
        has_data: false,
        data_source: 'unknown',
        overall_status: 'insufficient_data',
        total_available_records: 0,
        available_date_range: null,
        reference_window: null,
        comparison_window: null,
        reference_sample_count: 0,
        comparison_sample_count: 0,
        feature_results: [],
        longitudinal_windows: [],
        summary_narrative: 'No persisted behavioural telemetry records are stored for this account yet.',
      }),
    );

    renderDrift();

    expect(await screen.findByText('No Persisted Behavioural Telemetry')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Refresh Drift Analysis/i })).toBeInTheDocument();
    expect(screen.queryByText(/Balanced Work Pattern Scenario/i)).not.toBeInTheDocument();
  });

  it('renders ErrorAlert with retry recovery on API failure without synthetic fallback', async () => {
    const spy = vi
      .spyOn(apiClient, 'getTelemetryDrift')
      .mockRejectedValueOnce(new ApiClientError(503, 'Drift telemetry store offline'))
      .mockResolvedValueOnce(makeDriftResponse());

    renderDrift();

    expect(await screen.findByText('Unable to Load Drift Analytics')).toBeInTheDocument();
    expect(screen.getByText(/Drift telemetry store offline/i)).toBeInTheDocument();
    expect(screen.queryByText(/Balanced Work Pattern Scenario/i)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Retry Request/i }));

    await waitFor(() => {
      expect(spy).toHaveBeenCalledTimes(2);
    });
    expect(await screen.findByText('Strong Work Pattern Drift Detected')).toBeInTheDocument();
  });

  it('updates drift query windows via backend parameters and maintains user isolation', async () => {
    const spy = vi.spyOn(apiClient, 'getTelemetryDrift').mockResolvedValue(makeDriftResponse());

    const { unmount } = renderDrift();

    expect(await screen.findByText('Strong Work Pattern Drift Detected')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/Reference Baseline:/i), { target: { value: '30' } });
    fireEvent.change(screen.getByLabelText(/Comparison Window:/i), { target: { value: '14' } });

    await waitFor(() => {
      expect(spy).toHaveBeenCalledWith({ reference_days: 30, comparison_days: 14 });
    });

    unmount();

    vi.spyOn(apiClient, 'getCurrentUser').mockResolvedValue(
      makeUser({ id: 'user-drift-2', display_name: 'Isolated Second User' }),
    );
    spy.mockResolvedValueOnce(
      makeDriftResponse({
        user_id: 'user-drift-2',
        overall_status: 'no_drift',
        drifted_features_count: 0,
      }),
    );

    renderDrift();
    expect(await screen.findByText('No Behavioural Drift Detected')).toBeInTheDocument();
    expect(screen.getByText('Isolated Second User')).toBeInTheDocument();
  });

  it('keeps explicit demo mode strictly separated and allows switching back to live telemetry', async () => {
    localStorage.setItem('cognitive_twin_demo_mode', 'true');
    const spy = vi.spyOn(apiClient, 'getTelemetryDrift').mockResolvedValue(makeDriftResponse());

    renderDrift();

    expect(
      await screen.findByText(/Synthetic Demo Preview · Balanced Work Pattern Scenario/i),
    ).toBeInTheDocument();
    expect(screen.getByText('Synthetic Demo Mode')).toBeInTheDocument();
    expect(spy).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: /Use Live Data/i }));

    await waitFor(() => {
      expect(spy).toHaveBeenCalledWith({ reference_days: 14, comparison_days: 7 });
    });
    expect(await screen.findByText('Strong Work Pattern Drift Detected')).toBeInTheDocument();
  });
});
