import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { AuthProvider } from '../context/AuthContext';
import { DemoProvider } from '../context/DemoContext';
import { SimulationPage } from '../pages/SimulationPage';
import { apiClient, ApiClientError } from '../services/api';
import type {
  TelemetrySimulationBaselineResponse,
  TelemetrySimulationResponse,
  UserProfile,
} from '../types/api';

const makeUser = (overrides: Partial<UserProfile> = {}): UserProfile =>
  ({
    id: 'user-sim-1',
    username: 'simuser',
    display_name: 'Simulation User',
    is_active: true,
    created_at: '2026-04-01T00:00:00Z',
    roles: ['user'],
    authorized_scopes: ['user-sim-1'],
    ...overrides,
  }) as UserProfile;

const makeBaseline = (
  overrides: Partial<TelemetrySimulationBaselineResponse> = {},
): TelemetrySimulationBaselineResponse => ({
  user_id: 'user-sim-1',
  has_data: true,
  data_source: 'real_user_telemetry',
  training_data_source: 'synthetic_cohort',
  personalization_scope: 'user_observations_and_global_model',
  origin_date: '2026-05-12',
  total_available_records: 12,
  baseline_inputs: {
    record_date: '2026-05-12',
    focus_duration_hours: 4.0,
    work_session_duration_hours: 7.0,
    sleep_hours: 7.0,
    screen_time_hours: 8.0,
    interruption_count: 3,
    tasks_planned: 6,
    tasks_completed: 5,
    inactivity_duration_hours: 1.0,
    observed_productivity_score: 73.5,
    work_session_utilization: 0.5714,
    task_completion_rate: 0.8333,
    inactivity_ratio: 0.1429,
  },
  retrospective_baseline_prediction: 71.2,
  forecasting_baseline_prediction: 72.4,
  forecasting_eligible: true,
  forecasting_reason: null,
  parameter_mode_default: 'absolute',
  feature_bounds: {},
  limitations: 'Anchored to 2026-05-12 persisted observation; global synthetic-cohort model weights.',
  ...overrides,
});

const makeSimResult = (
  overrides: Partial<TelemetrySimulationResponse> = {},
): TelemetrySimulationResponse => ({
  user_id: 'user-sim-1',
  has_data: true,
  insufficient_data: false,
  data_source: 'real_user_telemetry',
  training_data_source: 'synthetic_cohort',
  personalization_scope: 'user_observations_and_global_model',
  task_type: 'retrospective_estimation',
  parameter_mode: 'absolute',
  origin_date: '2026-05-12',
  baseline_prediction: 71.2,
  simulated_prediction: 79.6,
  prediction_delta: 8.4,
  features_modified: [
    'focus_duration_hours',
    'work_session_duration_hours',
    'sleep_hours',
    'screen_time_hours',
    'interruption_count',
  ],
  recalculated_features: ['work_session_utilization'],
  applied_changes: [
    { feature: 'focus_duration_hours', baseline_value: 4.0, simulated_value: 6.0, delta: 2.0, recalculated: false },
    { feature: 'work_session_utilization', baseline_value: 0.5714, simulated_value: 0.8571, delta: 0.2857, recalculated: true },
  ],
  baseline_input: { focus_duration_hours: 4.0, work_session_utilization: 0.5714 },
  simulated_input: { focus_duration_hours: 6.0, work_session_utilization: 0.8571 },
  is_out_of_distribution: false,
  warnings: [],
  persisted: false,
  non_causal_disclaimer:
    'Under this retrospective regression model, the predicted productivity score changes by +8.40 points.',
  limitations: 'Hypothetical simulation only.',
  ...overrides,
});

function renderSimulation() {
  return render(
    <MemoryRouter>
      <AuthProvider>
        <DemoProvider>
          <SimulationPage />
        </DemoProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe('SimulationPage — Milestone 2.4.5 Real-User What-If Integration', () => {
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

  it('loads real persisted baseline, maps absolute slider values cleanly, and displays coupled recalculation & provenance', async () => {
    const baseSpy = vi.spyOn(apiClient, 'getSimulationBaseline').mockResolvedValue(makeBaseline());
    const simSpy = vi.spyOn(apiClient, 'runSimulation').mockResolvedValue(makeSimResult());

    renderSimulation();

    await waitFor(() => {
      expect(baseSpy).toHaveBeenCalledTimes(1);
    });

    expect(await screen.findByText(/Counterfactual Scenario Engine · real_user_telemetry/i)).toBeInTheDocument();
    expect(screen.getByText(/Origin: 2026-05-12 · Hypothetical Only \(Not Persisted\)/i)).toBeInTheDocument();
    expect(screen.getAllByText('71.2').length).toBeGreaterThan(0);

    // Move Focus slider to absolute target 6.0h -> no fake client delta math appears; shows Pending Run
    fireEvent.change(screen.getByLabelText(/Daily Focus Time/i), { target: { value: '6' } });
    expect(screen.getByText('Pending Run')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Run Model Simulation/i }));

    await waitFor(() => {
      expect(simSpy).toHaveBeenCalledWith({
        task_type: 'retrospective',
        parameter_mode: 'absolute',
        modifications: {
          focus_duration_hours: 6,
          work_session_duration_hours: 7,
          sleep_hours: 7,
          screen_time_hours: 8,
          interruption_count: 3,
        },
      });
    });

    expect(await screen.findByText('79.6')).toBeInTheDocument();
    expect(screen.getByText('+8.4 Pts')).toBeInTheDocument();
    expect(screen.getByText(/Work Session Utilization \(Coupled\)/i)).toBeInTheDocument();
    expect(screen.getByText('Backend Recalculated')).toBeInTheDocument();
    expect(screen.getAllByText(/synthetic_cohort/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/user_observations_and_global_model/i).length).toBeGreaterThan(0);
  });

  it('supports multiple consecutive scenarios and renders insufficient forecasting guidance clearly', async () => {
    vi.spyOn(apiClient, 'getSimulationBaseline').mockResolvedValue(
      makeBaseline({
        forecasting_baseline_prediction: null,
        forecasting_eligible: false,
        forecasting_reason: 'Found 3 day(s), requires 7 consecutive daily records.',
      }),
    );
    const simSpy = vi
      .spyOn(apiClient, 'runSimulation')
      .mockResolvedValueOnce(makeSimResult({ simulated_prediction: 78.0, prediction_delta: 6.8 }))
      .mockResolvedValueOnce(
        makeSimResult({
          insufficient_data: true,
          training_data_source: 'not_applicable',
          personalization_scope: 'user_observations_only',
          error: 'Found 3 day(s), requires 7 consecutive daily records.',
          baseline_prediction: null,
          simulated_prediction: null,
          prediction_delta: null,
        }),
      );

    renderSimulation();
    expect(await screen.findByText(/Counterfactual Scenario Engine · real_user_telemetry/i)).toBeInTheDocument();

    // First scenario (retrospective)
    fireEvent.click(screen.getByRole('button', { name: /Run Model Simulation/i }));
    expect(await screen.findByText('78.0')).toBeInTheDocument();

    // Second scenario switched to forecasting -> insufficient historical guidance shown
    fireEvent.change(screen.getByLabelText(/Estimation Paradigm/i), { target: { value: 'forecasting' } });
    expect(screen.getByText('Prospective LSTM Forecasting Requires 7 Consecutive Daily Records')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Run Model Simulation/i }));
    await waitFor(() => {
      expect(simSpy).toHaveBeenCalledTimes(2);
    });
    expect(await screen.findByText('Insufficient Historical Telemetry')).toBeInTheDocument();
  });

  it('renders empty state, API errors, and strict user isolation with zero synthetic fallback', async () => {
    const baseSpy = vi
      .spyOn(apiClient, 'getSimulationBaseline')
      .mockRejectedValueOnce(new ApiClientError(503, 'Telemetry simulator store offline'))
      .mockResolvedValueOnce(
        makeBaseline({
          has_data: false,
          data_source: 'unknown',
          training_data_source: 'not_applicable',
          personalization_scope: 'unknown',
          origin_date: null,
          baseline_inputs: null,
          retrospective_baseline_prediction: null,
          forecasting_baseline_prediction: null,
          forecasting_eligible: false,
          limitations: 'No persisted behavioural telemetry records exist yet.',
        }),
      );

    const { unmount } = renderSimulation();

    expect(await screen.findByText('Unable to Load Simulation Baseline')).toBeInTheDocument();
    expect(screen.getByText(/Telemetry simulator store offline/i)).toBeInTheDocument();
    expect(screen.queryByText(/Balanced Work Pattern Scenario/i)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Retry Request/i }));
    expect(await screen.findByText('No Persisted Behavioural Telemetry')).toBeInTheDocument();
    unmount();

    // Switch authenticated user -> loads second user's isolated baseline
    vi.spyOn(apiClient, 'getCurrentUser').mockResolvedValue(
      makeUser({ id: 'user-sim-2', display_name: 'Isolated User Two' }),
    );
    baseSpy.mockResolvedValueOnce(
      makeBaseline({
        user_id: 'user-sim-2',
        retrospective_baseline_prediction: 84.5,
      }),
    );

    renderSimulation();
    expect(await screen.findByText('Isolated User Two')).toBeInTheDocument();
    expect(screen.getAllByText('84.5').length).toBeGreaterThan(0);
  });

  it('keeps explicit demo mode separated and returns cleanly to live baseline on Use Live Data', async () => {
    localStorage.setItem('cognitive_twin_demo_mode', 'true');
    const baseSpy = vi.spyOn(apiClient, 'getSimulationBaseline').mockResolvedValue(makeBaseline());

    renderSimulation();

    expect(
      await screen.findByText(/Synthetic Demo Preview · Balanced Work Pattern Scenario/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/Synthetic Demo Mode:/i)).toBeInTheDocument();
    expect(baseSpy).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: /Use Live Data/i }));

    await waitFor(() => {
      expect(baseSpy).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByText(/Counterfactual Scenario Engine · real_user_telemetry/i)).toBeInTheDocument();
  });
});
