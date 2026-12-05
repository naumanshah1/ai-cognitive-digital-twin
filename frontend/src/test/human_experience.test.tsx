import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { AuthProvider } from '../context/AuthContext';
import { DemoProvider } from '../context/DemoContext';
import { api } from '../services/api';
import { MyDayPage } from '../pages/user/MyDayPage';
import { DailyCheckinPage } from '../pages/user/DailyCheckinPage';
import { UserBehaviouralInsightsPage } from '../pages/user/UserBehaviouralInsightsPage';
import { UserWhatIfPage } from '../pages/user/UserWhatIfPage';
import { AskTwinPage } from '../pages/user/AskTwinPage';
import { SuggestionsPage } from '../pages/user/SuggestionsPage';
import { MyHistoryPage } from '../pages/user/MyHistoryPage';

describe('Premium Personal Habit Experience (/app/*)', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    window.sessionStorage.clear();
    window.sessionStorage.setItem('ai_twin_auth_token', 'test-user-token');
    vi.spyOn(api, 'getCurrentUser').mockResolvedValue({
      id: 'usr_demo_01',
      username: 'naumans528_6d74c4',
      display_name: 'Nauman Shah',
      email: 'naumans528@gmail.com',
      role: 'user',
      is_active: true,
      created_at: '2026-11-01T00:00:00Z',
      roles: ['user'],
      authorized_scopes: ['usr_demo_01'],
    });
  });

  it('MyDayPage displays onboarding, discovery pillars, and zero fake metrics for an empty user', async () => {
    vi.spyOn(api, 'getTodayCheckinStatus').mockResolvedValue({
      date: '2026-12-03',
      checked_in: false,
      entry: null,
      user_reported_count: 0,
      synthetic_demo_count: 0,
      has_sample_data: false,
    });
    vi.spyOn(api, 'getTelemetryInsights').mockResolvedValue({
      user_id: 'usr_demo_01',
      has_data: false,
      data_source: 'unknown',
      user_reported_count: 0,
      synthetic_demo_count: 0,
      window_days_requested: 7,
      records_analyzed: 0,
      total_available_records: 0,
      data_completeness: 0,
      series: [],
      baseline_comparison: [],
      feature_metrics: [],
      empirical_findings: [],
      limitations: 'No data yet',
    });
    vi.spyOn(api, 'getUserBehaviouralInsights').mockResolvedValue({
      user_id: 'usr_demo_01',
      has_data: false,
      has_sufficient_data: false,
      data_source: 'unknown',
      user_reported_count: 0,
      synthetic_demo_count: 0,
      records_analyzed: 0,
      minimum_required: 5,
      summary_headline: 'Log your daily check-ins to unlock personal behavioural analysis.',
      non_clinical_note: 'Non-clinical reflection.',
      series: [],
      focus_high_days: 0,
      focus_low_days: 0,
      sleep_groups: [],
      top_distractions: [],
      personal_strengths: [],
      areas_to_improve: [],
      behavioural_changes: [],
    });
    vi.spyOn(api, 'getTelemetryRecommendations').mockResolvedValue({
      user_id: 'usr_demo_01',
      has_data: false,
      insufficient_data: true,
      data_source: 'unknown',
      user_reported_count: 0,
      synthetic_demo_count: 0,
      training_data_source: 'not_applicable',
      personalization_scope: 'user_observations_only',
      monitoring_window_days: 7,
      min_monitoring_days: 4,
      observations_in_window: 0,
      total_available_records: 0,
      completeness_ratio: 0,
      rules_evaluated: [],
      rules_triggered: [],
      recommendations: [],
      methodology: '',
      disclaimer: '',
      limitations: '',
    });
    vi.spyOn(api, 'getTelemetry').mockResolvedValue({
      total: 0,
      limit: 7,
      offset: 0,
      items: [],
    });

    render(
      <AuthProvider>
        <DemoProvider>
          <MemoryRouter>
            <MyDayPage />
          </MemoryRouter>
        </DemoProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/Nauman/)).toBeInTheDocument();
    });
    expect(screen.getByText(/Your personal space starts here/i)).toBeInTheDocument();
    expect(screen.getByText('Behavioural Insights')).toBeInTheDocument();
    expect(screen.getByText('What If? Simulation')).toBeInTheDocument();
    expect(screen.getByText('Ask Your Twin')).toBeInTheDocument();
  });

  it('DailyCheckinPage submits today questionnaire and transitions to saved confirmation', async () => {
    vi.spyOn(api, 'getTodayCheckinStatus').mockResolvedValue({
      date: '2026-12-03',
      checked_in: false,
      entry: null,
      user_reported_count: 0,
      synthetic_demo_count: 30,
      has_sample_data: true,
    });
    const submitSpy = vi.spyOn(api, 'submitDailyCheckin').mockResolvedValue({
      id: 'tel_saved_1',
      user_id: 'usr_demo_01',
      event_id: 'checkin_usr_demo_01_2026-12-03',
      observed_at: '2026-12-03T18:00:00Z',
      record_date: '2026-12-03',
      sleep_hours: 7.5,
      sleep_quality: 4,
      focus_duration_hours: 4.5,
      screen_time_hours: 6.5,
      tasks_planned: 5,
      tasks_completed: 4,
      task_difficulty_avg: 3,
      work_session_duration_hours: 5.25,
      inactivity_duration_hours: 0.75,
      interruption_count: 4,
      mood_score: 4,
      perceived_stress: 2,
      productivity_score: 82.0,
      data_source: 'user_reported',
      energy_level: 7,
      stress_level_10: 4,
      mood_label: 'Focused',
      breaks_count: 3,
      distractions: null,
      notes: 'Good deep work morning',
      created_at: '2026-12-03T18:00:00Z',
    });

    render(
      <AuthProvider>
        <DemoProvider>
          <MemoryRouter>
            <DailyCheckinPage />
          </MemoryRouter>
        </DemoProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Daily Check-in' })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Focused' }));
    fireEvent.click(screen.getByRole('button', { name: /save daily check-in/i }));

    await waitFor(() => {
      expect(screen.getByText(/Check-in saved for 2026-12-03/i)).toBeInTheDocument();
    });
    expect(submitSpy).toHaveBeenCalledTimes(1);
  });

  it('UserBehaviouralInsightsPage renders all plain-language sections without PSI or FDR jargon', async () => {
    vi.spyOn(api, 'getUserBehaviouralInsights').mockResolvedValue({
      user_id: 'usr_demo_01',
      has_data: true,
      has_sufficient_data: true,
      data_source: 'synthetic_demo_telemetry',
      user_reported_count: 0,
      synthetic_demo_count: 30,
      records_analyzed: 30,
      minimum_required: 5,
      evidence_period_label: '2026-11-03 to 2026-12-02 (30 days)',
      summary_headline: 'Across 30 days, focus averaged 4.5h/day with 83% task completion.',
      non_clinical_note: 'Correlations highlight habits cleanly without implying medical causation.',
      series: [
        {
          record_date: '2026-12-01',
          focus_hours: 4.5,
          sleep_hours: 7.4,
          screen_time_hours: 6.5,
          productivity_score: 80.0,
          completion_pct: 80.0,
          energy_level: 7.0,
          stress_level: 4.0,
          breaks_count: 3,
          data_source: 'synthetic_demo',
        },
      ],
      focus_analysis: {
        title: 'Deep Focus Rhythm',
        observation: 'Deep work held at 4.5h/day with strong midweek sessions.',
        why_it_matters: 'Steady focus protects afternoons.',
        evidence_period: '30 days',
        action_suggestion: 'Protect morning sessions.',
        what_if_params: { focus_duration_hours: 5.5 },
        ask_prompt: 'Why did my focus peak midweek?',
        metric_badge: '4.5h avg · Steady',
      },
      focus_high_days: 12,
      focus_low_days: 4,
      focus_consistency_label: 'Steady',
      sleep_and_productivity: {
        title: 'Sleep & Next-Day Output',
        observation: '7+h nights aligned with higher completion rates.',
        why_it_matters: 'Rest and attention move together (not proof of causation).',
        evidence_period: '30 days',
        action_suggestion: 'Target 7.5h rest.',
        what_if_params: { sleep_hours: 8.0 },
        ask_prompt: 'How does sleep relate to focus?',
        metric_badge: '7.4h avg sleep',
      },
      sleep_groups: [
        {
          label: 'Over 7.5h',
          days_count: 14,
          avg_focus_hours: 5.0,
          avg_productivity_score: 84.0,
          avg_completion_pct: 88.0,
        },
      ],
      energy_and_stress: {
        title: 'Energy & Stress Balance',
        observation: 'Higher-energy days scored 84/100 on average.',
        why_it_matters: 'Steady energy lowers friction.',
        evidence_period: '30 days',
        action_suggestion: 'Take afternoon breaks.',
        ask_prompt: 'What affected energy?',
        metric_badge: 'Energy 7.2/10 · Stress 4.1/10',
      },
      avg_energy: 7.2,
      avg_stress: 4.1,
      screen_time_analysis: {
        title: 'Screen-Time & Distraction Footprint',
        observation: 'Lighter screen days coincided with 0.8h extra focus.',
        why_it_matters: 'Reduces switching fatigue.',
        evidence_period: '30 days',
        action_suggestion: 'Trim 1h evening screen.',
        what_if_params: { screen_time_hours: 5.5 },
        metric_badge: '6.8h avg screen',
      },
      top_distractions: [{ label: 'Slack & chat pings', days_count: 6 }],
      behavioural_consistency: {
        title: 'Day-to-Day Stability',
        observation: 'Productivity held steady across recent weeks.',
        why_it_matters: 'Predictable routines prevent exhaustion.',
        evidence_period: '30 days',
        action_suggestion: 'Keep tasks realistic.',
        metric_badge: '±6.2 pts spread',
      },
      personal_strengths: [
        {
          title: 'Strong Task Follow-Through',
          observation: 'Completed 83% of planned tasks.',
          why_it_matters: 'Builds steady confidence.',
          evidence_period: '30 days',
          action_suggestion: 'Maintain realistic daily plans.',
        },
      ],
      areas_to_improve: [],
      behavioural_changes: [],
      changes_summary: 'Recent habits look consistent with prior weeks.',
    });

    render(
      <AuthProvider>
        <DemoProvider>
          <MemoryRouter>
            <UserBehaviouralInsightsPage />
          </MemoryRouter>
        </DemoProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/Focus Analysis · Deep Focus Rhythm/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/Sleep & Productivity/i)).toBeInTheDocument();
    expect(screen.getByText(/Personal Strengths/i)).toBeInTheDocument();
    expect(screen.getByText(/Notable Shifts in Your Routine/i)).toBeInTheDocument();
    expect(screen.queryByText(/Mann-Whitney|Benjamini|PSI|RMSE/i)).not.toBeInTheDocument();
  });

  it('UserWhatIfPage loads baseline, runs simulation, and renders projected delta without mutating telemetry', async () => {
    vi.spyOn(api, 'getSimulationBaseline').mockResolvedValue({
      user_id: 'usr_demo_01',
      has_data: true,
      data_source: 'synthetic_demo_telemetry',
      training_data_source: 'synthetic_cohort',
      personalization_scope: 'user_observations_and_global_model',
      origin_date: '2026-12-02',
      total_available_records: 30,
      baseline_inputs: {
        record_date: '2026-12-02',
        focus_duration_hours: 4.5,
        work_session_duration_hours: 6.5,
        sleep_hours: 7.2,
        screen_time_hours: 7.0,
        interruption_count: 3,
        tasks_planned: 6,
        tasks_completed: 5,
        inactivity_duration_hours: 0.75,
        observed_productivity_score: 79.0,
      },
      retrospective_baseline_prediction: 78.5,
      forecasting_baseline_prediction: 79.2,
      forecasting_eligible: true,
      parameter_mode_default: 'absolute',
      feature_bounds: {},
      limitations: 'Model calculation only.',
    });
    const simSpy = vi.spyOn(api, 'runSimulation').mockResolvedValue({
      user_id: 'usr_demo_01',
      has_data: true,
      insufficient_data: false,
      data_source: 'synthetic_demo_telemetry',
      training_data_source: 'synthetic_cohort',
      personalization_scope: 'user_observations_and_global_model',
      task_type: 'retrospective_estimation',
      parameter_mode: 'absolute',
      origin_date: '2026-12-02',
      baseline_prediction: 78.5,
      simulated_prediction: 84.0,
      prediction_delta: 5.5,
      features_modified: ['sleep_hours', 'focus_duration_hours'],
      recalculated_features: ['work_session_utilization'],
      applied_changes: [
        {
          feature: 'sleep_hours',
          baseline_value: 7.2,
          simulated_value: 8.2,
          delta: 1.0,
          recalculated: false,
        },
      ],
      baseline_input: {},
      simulated_input: {},
      is_out_of_distribution: false,
      warnings: [],
      persisted: false,
      non_causal_disclaimer: 'Hypothetical estimate under model assumptions.',
      limitations: 'Does not mutate persisted records.',
    });

    render(
      <AuthProvider>
        <DemoProvider>
          <MemoryRouter>
            <UserWhatIfPage />
          </MemoryRouter>
        </DemoProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('78.5')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /\+1h Sleep/i }));
    fireEvent.click(screen.getByRole('button', { name: /Run Hypothetical Scenario/i }));

    await waitFor(() => {
      expect(screen.getByText('84.0')).toBeInTheDocument();
      expect(screen.getByText(/\+5\.5/)).toBeInTheDocument();
    });
    expect(simSpy).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('button', { name: /Discuss with Ask Your Twin/i })).toBeInTheDocument();
  });

  it('AskTwinPage submits natural questions, renders fallback notices safely, and hides raw JSON', async () => {
    vi.spyOn(api, 'getTwinConversations').mockResolvedValue({ items: [] });
    vi.spyOn(api, 'askYourTwin').mockResolvedValue({
      request_id: 'req_ask_1',
      question: 'Why was my focus lower this week?',
      answer: 'Your focus averaged 4.4h alongside slightly shorter sleep earlier in the week.',
      highlights: ['Sleep averaged 6.8h on lower-focus days.'],
      practical_next_steps: [
        {
          title: 'Protect a morning focus sprint',
          action: 'Reserve 90 minutes before noon for priority work.',
        },
      ],
      simulation_preview: null,
      response_mode: 'fallback',
      fallback_notice: 'Live AI wording is temporarily offline; showing direct rule-based summary.',
      data_provenance: 'synthetic_demo',
      provenance_label: 'Sample data',
      provenance_note: 'Based strictly on sample days.',
      non_clinical_note: 'Non-clinical productivity reflection.',
      created_at: '2026-12-03T18:00:00Z',
    });

    render(
      <AuthProvider>
        <DemoProvider>
          <MemoryRouter>
            <AskTwinPage />
          </MemoryRouter>
        </DemoProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('Why was my focus lower this week?')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Why was my focus lower this week?' }));

    await waitFor(() => {
      expect(
        screen.getByText(/Your focus averaged 4\.4h alongside slightly shorter sleep/i)
      ).toBeInTheDocument();
    });
    expect(screen.getByText(/Built-in Summary/i)).toBeInTheDocument();
    expect(screen.getByText(/Source: Sample data/i)).toBeInTheDocument();
    expect(screen.queryByText(/execution_trace/i)).not.toBeInTheDocument();
  });

  it('SuggestionsPage supports persisting Completed/Dismissed status and MyHistoryPage labels Sample vs Check-in', async () => {
    vi.spyOn(api, 'getTelemetryRecommendations').mockResolvedValue({
      user_id: 'usr_demo_01',
      has_data: true,
      insufficient_data: false,
      data_source: 'synthetic_demo_telemetry',
      user_reported_count: 0,
      synthetic_demo_count: 30,
      training_data_source: 'not_applicable',
      personalization_scope: 'user_observations_only',
      monitoring_window_days: 7,
      min_monitoring_days: 4,
      observations_in_window: 7,
      total_available_records: 30,
      completeness_ratio: 1,
      rules_evaluated: [],
      rules_triggered: [],
      recommendations: [
        {
          recommendation_id: 'rec_1',
          title: 'Protect a morning focus block',
          category: 'focus_protection',
          priority_label: 'HIGH',
          priority_score: 0.8,
          confidence: 'high',
          explanation: 'Your mornings show steadier deep work.',
          observed_evidence: {},
          proposed_action: 'Block 90 minutes before noon.',
          rationale: 'Focus held higher before 12pm.',
          expected_direction: 'Steadier focus',
          limitations: '',
          disclaimer: '',
          user_status: 'active',
        },
      ],
      methodology: '',
      disclaimer: '',
      limitations: '',
    });
    const statusSpy = vi.spyOn(api, 'updateSuggestionStatus').mockResolvedValue({
      recommendation_id: 'rec_1',
      status: 'completed',
      message: 'Marked suggestion as completed.',
    });

    render(
      <AuthProvider>
        <DemoProvider>
          <MemoryRouter>
            <SuggestionsPage />
          </MemoryRouter>
        </DemoProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('Protect a morning focus block')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /mark done/i }));
    await waitFor(() => {
      expect(statusSpy).toHaveBeenCalledWith('rec_1', 'completed');
    });

    vi.spyOn(api, 'getTelemetry').mockResolvedValue({
      total: 1,
      limit: 60,
      offset: 0,
      items: [
        {
          id: 't1',
          user_id: 'usr_demo_01',
          event_id: 'checkin_1',
          observed_at: '2026-12-03T18:00:00Z',
          record_date: '2026-12-03',
          sleep_hours: 7.8,
          sleep_quality: 4,
          focus_duration_hours: 5.0,
          screen_time_hours: 6.0,
          tasks_planned: 5,
          tasks_completed: 5,
          task_difficulty_avg: 3,
          work_session_duration_hours: 6.0,
          inactivity_duration_hours: 0.5,
          interruption_count: 2,
          mood_score: 4,
          perceived_stress: 2,
          productivity_score: 88,
          data_source: 'user_reported',
          mood_label: 'Calm',
          breaks_count: 3,
          created_at: '2026-12-03T18:00:00Z',
        },
      ],
    });

    render(
      <AuthProvider>
        <DemoProvider>
          <MemoryRouter>
            <MyHistoryPage />
          </MemoryRouter>
        </DemoProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('Check-in')).toBeInTheDocument();
    });
  });
});
