import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { AuthProvider } from '../context/AuthContext';
import { DemoProvider } from '../context/DemoContext';
import { RecommendationsPage } from '../pages/RecommendationsPage';
import { apiClient, ApiClientError } from '../services/api';
import type { TelemetryRecommendationsResponse, UserProfile } from '../types/api';

const makeUser = (overrides: Partial<UserProfile> = {}): UserProfile =>
  ({
    id: 'user-rec-1',
    username: 'recuser',
    display_name: 'Recommendation User',
    is_active: true,
    created_at: '2026-04-01T00:00:00Z',
    roles: ['user'],
    authorized_scopes: ['user-rec-1'],
    ...overrides,
  }) as UserProfile;

const makeRecommendationsResponse = (
  overrides: Partial<TelemetryRecommendationsResponse> = {},
): TelemetryRecommendationsResponse => ({
  user_id: 'user-rec-1',
  has_data: true,
  insufficient_data: false,
  data_source: 'real_user_telemetry',
  training_data_source: 'not_applicable',
  personalization_scope: 'user_observations_only',
  evaluation_date: '2026-05-16',
  available_date_range: { start: '2026-05-01', end: '2026-05-16' },
  monitoring_window: { start: '2026-05-10', end: '2026-05-16' },
  monitoring_window_days: 7,
  min_monitoring_days: 4,
  observations_in_window: 7,
  total_available_records: 16,
  completeness_ratio: 1.0,
  rules_evaluated: ['REC-INT-001', 'REC-SES-001', 'REC-FOC-001', 'REC-SLP-001', 'REC-STR-001', 'REC-TSK-001'],
  rules_triggered: ['REC-INT-001', 'REC-SLP-001'],
  recommendations: [
    {
      recommendation_id: 'REC-SLP-001',
      title: 'Prioritize Regular Nocturnal Recovery Duration',
      category: 'sleep_recovery',
      priority_label: 'MODERATE',
      priority_score: 0.61,
      confidence: 'moderate',
      explanation: 'Average sleep was 5.4 hours/night across 7 observed days.',
      observed_evidence: {
        mean_sleep_hours: 5.4,
        days_evaluated: 7,
      },
      proposed_action: 'Establish a consistent pre-sleep wind-down boundary 45 minutes before target bedtime.',
      rationale: 'Adequate recovery supports executive control and sustained attention.',
      expected_direction: 'More consistent daytime focus recovery.',
      limitations: 'Sleep hours are self-reported or device-estimated duration totals.',
      disclaimer:
        'This suggestion is an exploratory heuristic derived from your recorded behavioral telemetry patterns.',
    },
    {
      recommendation_id: 'REC-INT-001',
      title: 'Review Work-Session Interruption Patterns',
      category: 'interruption_management',
      priority_label: 'HIGH',
      priority_score: 0.84,
      confidence: 'high',
      explanation: "Average daily interruptions reached 9.2 per day in the recent 7-day window (Cohen's d = +2.10).",
      observed_evidence: {
        mean_interruption_count: 9.2,
        drift_detected: true,
        cohens_d: 2.1,
      },
      proposed_action: 'Group routine notifications into designated 15-minute check-in windows.',
      rationale: 'Frequent context switches fragment sustained attention.',
      expected_direction: 'Reduced frequency of task interruptions during core work sessions.',
      limitations: 'Interruption counts reflect device events rather than intentional collaboration.',
      disclaimer:
        'This suggestion is an exploratory heuristic derived from your recorded behavioral telemetry patterns.',
    },
  ],
  methodology:
    'Deterministic rule-based heuristic analysis paired with Mann-Whitney U and Benjamini-Hochberg FDR drift checks across your personal observations only (not an individually ML-trained or peer-clustered model).',
  disclaimer:
    'This suggestion is an exploratory heuristic derived from your recorded behavioral telemetry patterns. It does not constitute clinical advice.',
  limitations: 'Rule-based suggestions grounded strictly in 7 observations (2026-05-01 to 2026-05-16).',
  ...overrides,
});

function renderRecommendations() {
  return render(
    <MemoryRouter>
      <AuthProvider>
        <DemoProvider>
          <RecommendationsPage />
        </DemoProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe('RecommendationsPage — Milestone 2.4.4 Real-User Explainable Recommendations', () => {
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

  it('renders prioritized real-user recommendations, observed_evidence, provenance, and zero cluster/demo claims', async () => {
    const spy = vi
      .spyOn(apiClient, 'getTelemetryRecommendations')
      .mockResolvedValue(makeRecommendationsResponse());

    renderRecommendations();

    await waitFor(() => {
      expect(spy).toHaveBeenCalledWith({ monitoring_days: 7 });
    });

    expect(await screen.findByText('Review Work-Session Interruption Patterns')).toBeInTheDocument();
    expect(screen.getByText('Prioritize Regular Nocturnal Recovery Duration')).toBeInTheDocument();

    // Verify descending priority ordering (REC-INT-001 score 84 before REC-SLP-001 score 61)
    const headings = screen.getAllByRole('heading', { level: 3 }).map((h) => h.textContent);
    expect(headings.indexOf('Review Work-Session Interruption Patterns')).toBeLessThan(
      headings.indexOf('Prioritize Regular Nocturnal Recovery Duration'),
    );

    // Provenance metadata displayed accurately
    expect(screen.getAllByText(/real_user_telemetry/i).length).toBeGreaterThan(0);
    expect(screen.getByText(/Training: not_applicable/i)).toBeInTheDocument();
    expect(screen.getAllByText(/user_observations_only/i).length).toBeGreaterThan(0);

    // Distinct Observed Evidence vs Suggested Guidance & limitations
    expect(screen.getAllByText(/Observed Personal Evidence/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Suggested Guidance \(General Action\):/i).length).toBeGreaterThan(0);
    expect(screen.getByText(/Mean Interruption Count:/i)).toBeInTheDocument();
    expect(screen.getByText('9.20')).toBeInTheDocument();
    expect(screen.getByText('Priority Score: 84/100')).toBeInTheDocument();

    // Never show false cluster/demo/persona wording
    expect(screen.queryByText(/peer-cohort benchmark clusters/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Balanced Work Pattern Scenario/i)).not.toBeInTheDocument();
  });

  it('renders REC-DAT-001 and insufficient-data explanation when telemetry history is sparse', async () => {
    vi.spyOn(apiClient, 'getTelemetryRecommendations').mockResolvedValue(
      makeRecommendationsResponse({
        has_data: true,
        insufficient_data: true,
        observations_in_window: 2,
        completeness_ratio: 0.2857,
        rules_evaluated: ['REC-DAT-001'],
        rules_triggered: ['REC-DAT-001'],
        recommendations: [
          {
            recommendation_id: 'REC-DAT-001',
            title: 'Maintain Consistent Behavioural Logging',
            category: 'data_collection',
            priority_label: 'NORMAL',
            priority_score: 0.56,
            confidence: 'low',
            explanation: 'Only 2 observation(s) were recorded in the recent 7-day monitoring window.',
            observed_evidence: { recorded_days: 2, required_days: 4, window_days: 7 },
            proposed_action: 'Continue logging daily activity metrics consistently over 5-7 days.',
            rationale: 'Statistical confidence depends on sufficient sample size.',
            expected_direction: 'Improved measurement stability.',
            limitations: 'Telemetry coverage (2/7 days) is below confidence threshold.',
            disclaimer: 'Exploratory non-clinical logging guidance.',
          },
        ],
        limitations: 'Insufficient recent coverage (2 observation(s) in the 7-day window; minimum 4 required).',
      }),
    );

    renderRecommendations();

    expect(
      await screen.findByText('Insufficient Observation Coverage for Behavioural Rule Evaluation'),
    ).toBeInTheDocument();
    expect(screen.getByText('Maintain Consistent Behavioural Logging')).toBeInTheDocument();
    expect(screen.getByText('Confidence: low')).toBeInTheDocument();
    expect(screen.getByText(/Recorded Days:/i)).toBeInTheDocument();
  });

  it('distinguishes empty telemetry and balanced no-issue telemetry cleanly without synthetic fallback', async () => {
    const spy = vi
      .spyOn(apiClient, 'getTelemetryRecommendations')
      .mockResolvedValueOnce(
        makeRecommendationsResponse({
          has_data: false,
          insufficient_data: true,
          data_source: 'unknown',
          observations_in_window: 0,
          total_available_records: 0,
          monitoring_window: null,
          recommendations: [],
          limitations: 'No persisted behavioural telemetry records exist for this account yet.',
        }),
      )
      .mockResolvedValueOnce(
        makeRecommendationsResponse({
          has_data: true,
          insufficient_data: false,
          rules_triggered: [],
          recommendations: [],
        }),
      );

    const { unmount } = renderRecommendations();
    expect(await screen.findByText('No Persisted Behavioural Telemetry')).toBeInTheDocument();
    expect(screen.queryByText(/Balanced Work Pattern Scenario/i)).not.toBeInTheDocument();
    unmount();

    renderRecommendations();
    expect(await screen.findByText('Balanced Routine — No Interventions Flagged')).toBeInTheDocument();
    expect(spy).toHaveBeenCalledTimes(2);
  });

  it('shows ErrorAlert with retry recovery on API failure and isolates accounts', async () => {
    const spy = vi
      .spyOn(apiClient, 'getTelemetryRecommendations')
      .mockRejectedValueOnce(new ApiClientError(503, 'Recommendation backend unavailable'))
      .mockResolvedValueOnce(makeRecommendationsResponse());

    const { unmount } = renderRecommendations();
    expect(await screen.findByText('Unable to Load Personal Recommendations')).toBeInTheDocument();
    expect(screen.getByText(/Recommendation backend unavailable/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Retry Request/i }));
    expect(await screen.findByText('Review Work-Session Interruption Patterns')).toBeInTheDocument();
    unmount();

    // Switch authenticated user -> fetches fresh scoped recommendations without client target_user_id
    vi.spyOn(apiClient, 'getCurrentUser').mockResolvedValue(
      makeUser({ id: 'user-rec-2', display_name: 'Second Account' }),
    );
    spy.mockResolvedValueOnce(
      makeRecommendationsResponse({
        user_id: 'user-rec-2',
        recommendations: [
          {
            recommendation_id: 'REC-TSK-001',
            title: 'Calibrate Daily Planned Task Volume',
            category: 'task_calibration',
            priority_label: 'MODERATE',
            priority_score: 0.52,
            confidence: 'moderate',
            explanation: 'Completion rate averaged 42% across planned tasks.',
            observed_evidence: { completion_rate: 0.42 },
            proposed_action: 'Cap planned daily primary tasks to 3-4 essential items.',
            rationale: 'Calibrating estimates reduces carryover backlog.',
            expected_direction: 'Higher task closure rate.',
            limitations: 'Multi-day projects can span multiple days.',
            disclaimer: 'Exploratory non-clinical suggestion.',
          },
        ],
      }),
    );

    renderRecommendations();
    expect(await screen.findByText('Calibrate Daily Planned Task Volume')).toBeInTheDocument();
    expect(screen.getByText('Second Account')).toBeInTheDocument();
  });

  it('keeps explicit demo mode separated and returns to live telemetry on Use Live Data', async () => {
    localStorage.setItem('cognitive_twin_demo_mode', 'true');
    const spy = vi
      .spyOn(apiClient, 'getTelemetryRecommendations')
      .mockResolvedValue(makeRecommendationsResponse());

    renderRecommendations();

    expect(
      await screen.findByText(/Synthetic Demo Preview · Balanced Work Pattern Scenario/i),
    ).toBeInTheDocument();
    expect(screen.getAllByText(/synthetic_demo_telemetry/i).length).toBeGreaterThan(0);
    expect(spy).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: /Use Live Data/i }));

    await waitFor(() => {
      expect(spy).toHaveBeenCalledWith({ monitoring_days: 7 });
    });
    expect(await screen.findByText('Review Work-Session Interruption Patterns')).toBeInTheDocument();
  });
});
