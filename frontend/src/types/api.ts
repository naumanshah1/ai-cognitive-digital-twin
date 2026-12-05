/**
 * API Type Definitions matching FastAPI Pydantic Models
 */

export interface HealthResponse {
  status: 'ok' | 'degraded' | string;
  environment: string;
  version: string;
}

export interface ReadinessComponent {
  status: 'ready' | 'unreachable' | 'degraded' | string;
  latency_ms?: number | null;
  message?: string | null;
}

export interface ReadinessResponse {
  status: 'ready' | 'unready' | string;
  environment: string;
  version: string;
  components: Record<string, ReadinessComponent>;
}

export interface UserProfile {
  id: string;
  username: string;
  display_name: string;
  email?: string | null;
  role?: string | null;
  is_active: boolean;
  created_at: string;
  roles: string[];
  authorized_scopes: string[];
}

export interface AgentRunRequest {
  goal: string;
  target_user_id?: string;
  simulation_params?: Record<string, number | string | boolean>;
  constraints?: string[];
  request_id?: string;
}

export interface RecommendationItem {
  category?: string;
  priority_score?: number;
  title?: string;
  rationale?: string;
  action?: string;
  evidence?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface SimulationResult {
  task_type?: string;
  baseline_productivity?: number;
  simulated_productivity?: number;
  delta?: number;
  baseline_prediction?: number;
  simulated_prediction?: number;
  prediction_delta?: number;
  origin_date?: string;
  features_modified?: Record<string, unknown>;
  out_of_distribution_warnings?: string[];
  warnings?: string[];
  is_out_of_distribution?: boolean;
  non_causal_disclaimer?: string;
  [key: string]: unknown;
}

export interface VerificationData {
  is_verified: boolean;
  verification_status?:
  | 'verified'
  | 'partially_verified'
  | 'insufficient_evidence'
  | 'unverified'
  | 'rejected'
  | 'non_analytical_clarification'
  | string;
  analytical_verification?: boolean;
  unsupported_claims: string[];
  disclosed_limitations: string[];
  missing_evidence?: string[];
}

export interface ExecutionTraceStep {
  step?: string;
  tool_name?: string;
  tool?: string;
  status: string;
  executed?: boolean;
  duration_ms?: number;
  latency?: number;
  timestamp?: number;
  data_source?: string;
  training_data_source?: string;
  personalization_scope?: string;
  [key: string]: unknown;
}

export interface AgentRunResponse {
  request_id: string;
  user_id: string;
  status: 'COMPLETED' | 'PARTIAL' | 'REJECTED' | 'FAILED' | string;
  execution_mode: string;
  provider: string;
  model: string;
  execution_latency: number;
  summary: string;
  findings: string[];
  recommendations: RecommendationItem[];
  simulation_result?: SimulationResult | null;
  verification: VerificationData;
  data_source?: string;
  training_data_source?: string;
  personalization_scope?: string;
  execution_trace_summary: ExecutionTraceStep[];
  disclaimer: string;
  error?: {
    category: string;
    message: string;
    retryable?: boolean;
  } | null;
}

export interface HistoryItem {
  id: string;
  request_id: string;
  user_id: string;
  status: string;
  user_goal: string;
  provider: string;
  model: string;
  execution_mode: string;
  execution_latency: number;
  findings_count: number;
  recommendations_count: number;
  simulation_performed: boolean;
  verification_passed: boolean;
  error_category?: string | null;
  findings_summary?: string | null;
  created_at: string;
}

export interface HistoryListResponse {
  total: number;
  limit: number;
  offset: number;
  items: HistoryItem[];
}

export interface HistoryToolCallItem {
  tool_name: string;
  status: string;
  executed?: boolean;
  duration_ms?: number;
  data_source?: string;
  training_data_source?: string;
  personalization_scope?: string;
  error_message?: string | null;
}

export interface HistoryDetailResponse extends HistoryItem {
  snapshot_complete?: boolean;
  provider_mode?: string | null;
  fallback_used?: boolean | null;
  tools_called: HistoryToolCallItem[];
  findings?: string[] | null;
  recommendations?: RecommendationItem[] | null;
  simulation_result?: SimulationResult | null;
  verification?: VerificationData | null;
  data_source?: string | null;
  training_data_source?: string | null;
  personalization_scope?: string | null;
  disclaimer?: string | null;
  error_message?: string | null;
  error?: {
    category?: string;
    message?: string;
    retryable?: boolean;
  } | null;
}

export interface ApiErrorDetail {
  error_code: string;
  message: string;
  request_id?: string | null;
  timestamp: string;
  details?: Record<string, unknown> | null;
}

// --- Authentication Types ---

export interface AuthUser {
  id: string;
  username: string;
  display_name: string;
  email?: string | null;
  role: 'user' | 'admin' | string;
  created_at: string;
}

export interface RegisterRequest {
  email: string;
  password: string;
  name?: string;
  username?: string;
  display_name?: string;
}

export interface LoginRequest {
  email_or_username: string;
  password: string;
}

export interface AuthResponse {
  token: string;
  token_type: string;
  expires_in_hours: number;
  user: UserProfile;
}

// --- Admin Experience Types ---

export interface AdminOverviewMetrics {
  total_users: number;
  active_users: number;
  inactive_users?: number;
  total_executions: number;
  completed_executions: number;
  failed_executions: number;
  success_rate_percent?: number | null;
  database_status: string;
  database_latency_ms?: number | null;
  ml_models_status: string;
  ml_models_initialized?: boolean;
  recent_executions: HistoryItem[];
}

export interface AdminUserItem {
  id: string;
  username: string;
  display_name: string;
  email?: string | null;
  role: string;
  is_active: boolean;
  execution_count: number;
  created_at: string;
  updated_at?: string;
}

export interface AdminUserListResponse {
  total: number;
  limit: number;
  offset: number;
  items: AdminUserItem[];
}

export interface AdminAuditItem extends HistoryItem {
  error_message?: string | null;
}

export interface AdminAuditListResponse {
  total: number;
  limit: number;
  offset: number;
  items: AdminAuditItem[];
}

export interface AdminSystemDiagnostics {
  status: string;
  app_name?: string;
  environment: string;
  version: string;
  database: {
    status: string;
    message?: string | null;
    dialect?: string | null;
    database_name?: string | null;
    pool_size?: number | null;
    max_overflow?: number | null;
    pool_timeout?: number | null;
    checked_in?: number | null;
    checked_out?: number | null;
    overflow?: number | null;
    latency_ms?: number | null;
  };
  cognitive_engine: {
    status: string;
    default_mode?: string | null;
    gemini_key_configured?: boolean | null;
    gemini_model_name?: string | null;
    models_initialized?: boolean | null;
  };
  models?: Record<string, any>;
  rate_limiting?: Record<string, any>;
  security?: Record<string, any>;
}

export interface AdminAnalyticsResponse {
  total_executions: number;
  completed_executions: number;
  partial_executions?: number;
  failed_executions: number;
  success_rate_percent?: number | null;
  avg_latency_ms?: number | null;
  p50_latency_ms?: number | null;
  p95_latency_ms?: number | null;
  provider_distribution: Record<string, number>;
  tool_usage: Record<string, number>;
  execution_timeline: Array<{ date: string; executions: number }>;
  benchmark_baseline_productivity?: number | null;
  benchmark_baseline_focus_hours?: number | null;
  telemetry_records_count?: number;
  user_reported_records_count?: number;
  synthetic_demo_records_count?: number;
  active_checkin_users_count?: number;
  simulation_executions_count?: number;
  fallback_executions_count?: number;
  recent_checkins_by_day?: Array<{ date: string; entries: number }>;
  days_filter?: number | null;
  ml_evaluation?: {
    available: boolean;
    dataset?: {
      total_rows?: number | null;
      total_columns?: number | null;
      valid_row_count?: number | null;
      n_users?: number | null;
      n_days?: number | null;
      split_strategy?: string | null;
      train?: { row_count: number; user_count: number; min_date: string; max_date: string; unique_dates: number } | null;
      validation?: { row_count: number; user_count: number; min_date: string; max_date: string; unique_dates: number } | null;
      test?: { row_count: number; user_count: number; min_date: string; max_date: string; unique_dates: number } | null;
      train_ratio?: number | null;
      val_ratio?: number | null;
      test_ratio?: number | null;
      date_overlap_detected?: boolean | null;
      regression_feature_count?: number | null;
      regression_features?: string[];
      sequence_feature_count?: number | null;
      sequence_features?: string[];
      monitored_drift_features?: string[];
    } | null;
    regression?: {
      timestamp_utc?: string | null;
      selected_model?: string | null;
      selection_criterion?: string | null;
      validation_metrics?: { mae: number; rmse: number; r2: number; sample_count: number } | null;
      test_metrics?: { mae: number; rmse: number; r2: number; sample_count: number } | null;
      oracle_benchmark_test?: { mae: number; rmse: number; r2: number; sample_count: number } | null;
      candidates?: Array<{
        model_name: string;
        model_type: string;
        train_metrics?: { mae: number; rmse: number; r2: number; sample_count: number } | null;
        val_metrics?: { mae: number; rmse: number; r2: number; sample_count: number } | null;
        test_metrics?: { mae: number; rmse: number; r2: number; sample_count: number } | null;
        top_features?: Array<{ feature: string; weight: number }>;
      }>;
    } | null;
    temporal_lstm?: {
      timestamp_utc?: string | null;
      selected_model?: string | null;
      criterion?: string | null;
      task_definition?: Record<string, unknown>;
      sequence_counts?: Record<string, { train_sequences: number; val_sequences: number; test_sequences: number }>;
      val_metrics?: { mae: number; rmse: number; r2: number; sample_count: number } | null;
      test_metrics?: { mae: number; rmse: number; r2: number; sample_count: number } | null;
      lstm_beats_baselines?: boolean;
      candidates?: Array<{
        key: string;
        name: string;
        val_metrics?: { mae: number; rmse: number; r2: number; sample_count: number } | null;
        test_metrics?: { mae: number; rmse: number; r2: number; sample_count: number } | null;
        hyperparameters?: Record<string, unknown>;
      }>;
    } | null;
    clustering?: {
      timestamp_utc?: string | null;
      daily?: {
        features?: string[];
        candidate_k_evaluations?: Array<{
          k: number;
          silhouette: number;
          davies_bouldin: number;
          calinski_harabasz: number;
          inertia: number;
          cluster_proportions?: number[];
        }>;
        metric_optimal_k2?: { silhouette_score: number; davies_bouldin_score: number; stability_mean_ari: number; saved_model: string } | null;
        exploratory_operational_k3?: { silhouette_score: number; davies_bouldin_score: number; stability_mean_ari: number; saved_model: string } | null;
      };
      user_level?: {
        features?: string[];
        candidate_k_evaluations?: Array<{
          k: number;
          silhouette: number;
          davies_bouldin: number;
          calinski_harabasz: number;
          inertia: number;
          cluster_proportions?: number[];
        }>;
        primary_selected_k2?: { silhouette_score: number; davies_bouldin_score: number; stability_mean_ari: number; saved_model: string } | null;
        exploratory_k3?: { silhouette_score: number; davies_bouldin_score: number; stability_mean_ari: number; saved_model: string } | null;
      };
    } | null;
    drift?: {
      timestamp_utc?: string | null;
      cohort?: Record<string, unknown>;
      detector_configuration?: Record<string, unknown>;
      scenarios_evaluated?: {
        stable_control?: { evaluation_date: string; valid_tests: number; false_alarms: number; false_alarm_rate: number };
        focus_drop?: { evaluation_date: string; target_feature: string; detection_count: number; detection_rate_sensitivity: number; unrelated_features_fpr: number };
        stress_spike?: { evaluation_date: string; target_feature: string; detection_count: number; detection_rate_sensitivity: number; unrelated_features_fpr: number };
        recovery_and_return_to_baseline?: { return_to_baseline_verified_count: number; return_to_baseline_rate: number; perturbed_detection_count: number };
      };
    } | null;
  } | null;
}

export interface AdminSecurityResponse {
  total_registered_users: number;
  admin_accounts_count: number;
  regular_accounts_count: number;
  active_accounts_count?: number | null;
  active_sessions_count?: number | null;
  session_tracking_mode?: string;
  revoked_tokens_count?: number;
  security_posture: Record<string, string>;
  recent_access_events: Array<{
    event_type: string;
    actor: string;
    role: string;
    status: string;
    timestamp?: string | null;
    description: string;
  }>;
}

export interface AdminConfigurationResponse {
  app_name: string;
  app_env: string;
  app_version: string;
  database: Record<string, any>;
  llm: Record<string, any>;
  frameworks: Record<string, any>;
  security_policies: Record<string, any>;
  database_migrations: Record<string, any>;
}

export interface ChangePasswordRequest {
  current_password: string;
  new_password: string;
}

// --- Persistent Behavioural Telemetry Types ---

export interface TelemetryRecord {
  id: string;
  user_id: string;
  event_id: string;
  observed_at: string;
  record_date: string;
  sleep_hours: number;
  sleep_quality?: number | null;
  focus_duration_hours: number;
  screen_time_hours: number;
  tasks_planned: number;
  tasks_completed: number;
  task_difficulty_avg: number;
  work_session_duration_hours: number;
  inactivity_duration_hours: number;
  interruption_count: number;
  mood_score?: number | null;
  perceived_stress?: number | null;
  productivity_score: number;
  data_source?: 'user_reported' | 'synthetic_demo' | string;
  energy_level?: number | null;
  stress_level_10?: number | null;
  mood_label?: string | null;
  breaks_count?: number | null;
  distractions?: string | null;
  notes?: string | null;
  created_at: string;
}

export type TelemetrySourceFilter = 'all' | 'user_reported' | 'synthetic_demo';

export interface TelemetryListResponse {
  total: number;
  limit: number;
  offset: number;
  items: TelemetryRecord[];
}

export interface TelemetryInsightsPoint {
  record_date: string;
  sleep_hours: number;
  sleep_quality?: number | null;
  focus_duration_hours: number;
  screen_time_hours: number;
  tasks_planned: number;
  tasks_completed: number;
  work_session_duration_hours: number;
  inactivity_duration_hours: number;
  interruption_count: number;
  mood_score?: number | null;
  perceived_stress?: number | null;
  productivity_score: number;
  task_completion_rate?: number | null;
  work_session_utilization?: number | null;
  inactivity_ratio?: number | null;
  rolling_focus_std_7d?: number | null;
  work_session_frequency_7d?: number | null;
}

export interface TelemetryInsightsSummary {
  focus_duration_hours?: number | null;
  work_session_duration_hours?: number | null;
  sleep_hours?: number | null;
  screen_time_hours?: number | null;
  interruption_count?: number | null;
  inactivity_duration_hours?: number | null;
  task_completion_rate?: number | null;
  work_session_utilization?: number | null;
  productivity_score?: number | null;
  mood_score?: number | null;
  perceived_stress?: number | null;
  sleep_quality?: number | null;
}

export interface TelemetryBaselineComparisonItem {
  metric: string;
  unit: string;
  baseline?: number | null;
  recent?: number | null;
}

export interface TelemetryFeatureMetricItem {
  key: string;
  label: string;
  baseline_mean?: number | null;
  period_mean?: number | null;
  observed_std?: number | null;
  unit: string;
  signal_status: string;
  sample_count: number;
}

export interface TelemetryInsightsResponse {
  user_id: string;
  has_data: boolean;
  data_source: string;
  user_reported_count?: number;
  synthetic_demo_count?: number;
  window_days_requested: number;
  records_analyzed: number;
  total_available_records: number;
  date_range?: {
    start: string;
    end: string;
  } | null;
  available_date_range?: {
    start: string;
    end: string;
  } | null;
  data_completeness: number;
  summary?: TelemetryInsightsSummary | null;
  series: TelemetryInsightsPoint[];
  baseline_comparison: TelemetryBaselineComparisonItem[];
  feature_metrics: TelemetryFeatureMetricItem[];
  empirical_findings: string[];
  limitations: string;
}

export interface TelemetryDriftDistributionStats {
  count: number;
  mean?: number | null;
  std?: number | null;
  median?: number | null;
}

export interface TelemetryDriftMethodology {
  hypothesis_test: string;
  multiple_testing_correction: string;
  effect_size_metric: string;
  divergence_metrics: string[];
  significance_alpha: number;
  moderate_effect_threshold: number;
  strong_effect_threshold: number;
  psi_moderate_threshold: number;
  psi_strong_threshold: number;
  min_reference_samples: number;
  min_comparison_samples: number;
}

export interface TelemetryDriftFeatureItem {
  feature: string;
  label: string;
  unit: string;
  status: 'strong_drift' | 'tentative_drift' | 'no_drift' | 'insufficient_data' | string;
  direction: 'increase' | 'decrease' | 'stable' | string;
  reference_summary?: TelemetryDriftDistributionStats | null;
  comparison_summary?: TelemetryDriftDistributionStats | null;
  mean_difference?: number | null;
  median_difference?: number | null;
  change_pct?: number | null;
  cohens_d?: number | null;
  wasserstein_distance?: number | null;
  psi?: number | null;
  p_value_raw?: number | null;
  p_value_adjusted?: number | null;
  is_statistically_significant: boolean;
  is_practically_meaningful: boolean;
  rationale: string;
}

export interface TelemetryDriftTimelinePoint {
  window_start: string;
  window_end: string;
  label: string;
  sample_count: number;
  avg_focus_hours?: number | null;
  avg_productivity_score?: number | null;
  productivity_std?: number | null;
  mean_completion_rate?: number | null;
}

export interface TelemetryDriftResponse {
  user_id: string;
  has_data: boolean;
  data_source: string;
  user_reported_count?: number;
  synthetic_demo_count?: number;
  evaluation_date?: string | null;
  available_date_range?: {
    start: string;
    end: string;
  } | null;
  total_available_records: number;
  reference_window_days: number;
  comparison_window_days: number;
  reference_window?: {
    start: string;
    end: string;
  } | null;
  comparison_window?: {
    start: string;
    end: string;
  } | null;
  reference_sample_count: number;
  comparison_sample_count: number;
  overall_status: 'no_drift' | 'tentative_drift' | 'strong_drift' | 'insufficient_data' | string;
  evaluated_features_count: number;
  drifted_features_count: number;
  strong_drift_features: string[];
  tentative_drift_features: string[];
  insufficient_data_features: string[];
  methodology: TelemetryDriftMethodology;
  feature_results: TelemetryDriftFeatureItem[];
  longitudinal_windows: TelemetryDriftTimelinePoint[];
  summary_narrative: string;
  limitations: string;
}

export interface TelemetryRecommendationItem {
  recommendation_id: string;
  title: string;
  category: string;
  priority_label: 'HIGH' | 'MODERATE' | 'NORMAL' | string;
  priority_score: number;
  confidence: 'high' | 'moderate' | 'low' | string;
  explanation: string;
  observed_evidence: Record<string, unknown>;
  proposed_action: string;
  rationale: string;
  expected_direction: string;
  limitations: string;
  disclaimer: string;
  user_status?: 'active' | 'completed' | 'dismissed';
}

export interface TelemetryRecommendationsResponse {
  user_id: string;
  has_data: boolean;
  insufficient_data: boolean;
  data_source: string;
  user_reported_count?: number;
  synthetic_demo_count?: number;
  training_data_source: string;
  personalization_scope: string;
  evaluation_date?: string | null;
  available_date_range?: {
    start: string;
    end: string;
  } | null;
  monitoring_window?: {
    start: string;
    end: string;
  } | null;
  monitoring_window_days: number;
  min_monitoring_days: number;
  observations_in_window: number;
  total_available_records: number;
  completeness_ratio: number;
  rules_evaluated: string[];
  rules_triggered: string[];
  recommendations: TelemetryRecommendationItem[];
  methodology: string;
  disclaimer: string;
  limitations: string;
}

export interface TelemetrySimulationBaselineInputs {
  record_date: string;
  focus_duration_hours: number;
  work_session_duration_hours: number;
  sleep_hours: number;
  screen_time_hours: number;
  interruption_count: number;
  tasks_planned: number;
  tasks_completed: number;
  inactivity_duration_hours: number;
  observed_productivity_score: number;
  work_session_utilization?: number | null;
  task_completion_rate?: number | null;
  inactivity_ratio?: number | null;
}

export interface TelemetrySimulationBaselineResponse {
  user_id: string;
  has_data: boolean;
  data_source: string;
  training_data_source: string;
  personalization_scope: string;
  origin_date?: string | null;
  total_available_records: number;
  baseline_inputs?: TelemetrySimulationBaselineInputs | null;
  retrospective_baseline_prediction?: number | null;
  forecasting_baseline_prediction?: number | null;
  forecasting_eligible: boolean;
  forecasting_reason?: string | null;
  parameter_mode_default: 'absolute' | 'relative';
  feature_bounds: Record<string, Record<string, number>>;
  limitations: string;
}

export interface TelemetrySimulationChangeItem {
  feature: string;
  baseline_value?: number | null;
  simulated_value?: number | null;
  delta?: number | null;
  recalculated: boolean;
}

export interface TelemetrySimulationRequest {
  task_type: 'retrospective' | 'forecasting';
  parameter_mode?: 'absolute' | 'relative';
  modifications: Record<string, number>;
}

export interface TelemetrySimulationResponse {
  user_id: string;
  has_data: boolean;
  insufficient_data: boolean;
  error_code?: string | null;
  error?: string | null;
  data_source: string;
  training_data_source: string;
  personalization_scope: string;
  task_type: string;
  parameter_mode: 'absolute' | 'relative';
  origin_date?: string | null;
  baseline_prediction?: number | null;
  simulated_prediction?: number | null;
  prediction_delta?: number | null;
  features_modified: string[];
  recalculated_features: string[];
  applied_changes: TelemetrySimulationChangeItem[];
  baseline_input: Record<string, unknown>;
  simulated_input: Record<string, unknown>;
  is_out_of_distribution: boolean;
  warnings: string[];
  persisted: boolean;
  non_causal_disclaimer: string;
  limitations: string;
}

export interface DailyCheckinPayload {
  record_date?: string;
  sleep_hours: number;
  sleep_quality?: number | null;
  energy_level?: number | null;
  focus_hours: number;
  screen_time_hours: number;
  tasks_planned: number;
  tasks_completed: number;
  stress_level?: number | null;
  mood_label?: string | null;
  breaks_count?: number | null;
  task_difficulty_avg?: number;
  distractions?: string | null;
  notes?: string | null;
}

export interface DailyCheckinStatusResponse {
  date: string;
  checked_in: boolean;
  entry?: TelemetryRecord | null;
  user_reported_count: number;
  synthetic_demo_count: number;
  has_sample_data: boolean;
}

export interface PatternInsightItem {
  pattern_id: string;
  title: string;
  category: string;
  summary: string;
  detail: string;
  confidence_note: string;
  sample_size: number;
  metric_highlight?: string | null;
}

export interface PersonalPatternsResponse {
  user_id: string;
  has_data: boolean;
  has_sufficient_data: boolean;
  data_source: string;
  user_reported_count: number;
  synthetic_demo_count: number;
  records_analyzed: number;
  minimum_required: number;
  patterns: PatternInsightItem[];
  summary_message: string;
  non_causal_note: string;
}

export interface SampleDataDeleteResponse {
  deleted_count: number;
  remaining_user_reported_count: number;
  message: string;
}

export interface SuggestionFeedbackResponse {
  recommendation_id: string;
  status: 'active' | 'completed' | 'dismissed';
  message: string;
}

export interface UserInsightPoint {
  record_date: string;
  focus_hours: number;
  sleep_hours: number;
  screen_time_hours: number;
  productivity_score: number;
  completion_pct: number;
  energy_level: number;
  stress_level: number;
  breaks_count?: number | null;
  data_source: string;
}

export interface SleepGroupSummary {
  label: string;
  days_count: number;
  avg_focus_hours: number;
  avg_productivity_score: number;
  avg_completion_pct: number;
}

export interface BehaviouralNarrativeBlock {
  title: string;
  observation: string;
  why_it_matters: string;
  evidence_period: string;
  action_suggestion: string;
  what_if_params?: Record<string, number> | null;
  ask_prompt?: string | null;
  metric_badge?: string | null;
}

export interface BehaviouralShiftItem {
  habit_area: string;
  direction: 'higher' | 'lower' | 'shifted' | string;
  earlier_avg?: number | null;
  recent_avg?: number | null;
  unit: string;
  summary: string;
  why_it_matters: string;
  action_suggestion: string;
}

export interface ForecastPreview {
  eligible: boolean;
  predicted_score?: number | null;
  recent_avg_score?: number | null;
  direction?: 'higher' | 'lower' | 'steady' | null;
  explanation: string;
  disclaimer: string;
}

export interface DistractionSummaryItem {
  label: string;
  days_count: number;
}

export interface UserBehaviouralAnalysisResponse {
  user_id: string;
  has_data: boolean;
  has_sufficient_data: boolean;
  data_source: string;
  user_reported_count: number;
  synthetic_demo_count: number;
  records_analyzed: number;
  minimum_required: number;
  evidence_period_label?: string | null;
  summary_headline: string;
  non_clinical_note: string;
  series: UserInsightPoint[];
  focus_analysis?: BehaviouralNarrativeBlock | null;
  focus_high_days: number;
  focus_low_days: number;
  focus_consistency_label?: string | null;
  sleep_and_productivity?: BehaviouralNarrativeBlock | null;
  sleep_groups: SleepGroupSummary[];
  energy_and_stress?: BehaviouralNarrativeBlock | null;
  avg_energy?: number | null;
  avg_stress?: number | null;
  screen_time_analysis?: BehaviouralNarrativeBlock | null;
  top_distractions: DistractionSummaryItem[];
  behavioural_consistency?: BehaviouralNarrativeBlock | null;
  personal_strengths: BehaviouralNarrativeBlock[];
  areas_to_improve: BehaviouralNarrativeBlock[];
  behavioural_changes: BehaviouralShiftItem[];
  changes_summary?: string | null;
  forecast_preview?: ForecastPreview | null;
}

export interface TwinChatMessage {
  role: 'user' | 'assistant';
  content: string;
}

export interface TwinAskRequest {
  question: string;
  conversation_history?: TwinChatMessage[];
  simulation_params?: Record<string, number>;
  source_filter?: TelemetrySourceFilter;
}

export interface TwinPracticalStep {
  title: string;
  action: string;
  reason?: string | null;
}

export interface TwinSimulationPreview {
  baseline_score?: number | null;
  projected_score?: number | null;
  delta_points?: number | null;
  disclaimer: string;
}

export interface TwinAskResponse {
  request_id: string;
  question: string;
  answer: string;
  highlights: string[];
  practical_next_steps: TwinPracticalStep[];
  simulation_preview?: TwinSimulationPreview | null;
  response_mode: 'ai' | 'fallback' | 'insufficient_data' | 'clarification';
  fallback_notice?: string | null;
  data_provenance: 'user_reported' | 'synthetic_demo' | 'mixed' | 'unknown';
  provenance_label: string;
  provenance_note: string;
  non_clinical_note: string;
  created_at: string;
}

export interface TwinConversationItem {
  request_id: string;
  question: string;
  answer: string;
  highlights: string[];
  response_mode: 'ai' | 'fallback' | 'insufficient_data' | 'clarification';
  data_provenance: string;
  created_at: string;
}

export interface TwinConversationListResponse {
  items: TwinConversationItem[];
}

