import React, { useState, useEffect, useMemo, useCallback } from 'react';
import {
  BrainCircuit,
  Send,
  Sparkles,
  Terminal,
  ShieldCheck,
  BarChart2,
  Activity,
  Layers,
  ChevronDown,
  ChevronUp,
  Info,
  Calendar,
} from 'lucide-react';
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from 'recharts';
import { useAuth } from '../context/AuthContext';
import { useDemo } from '../context/DemoContext';
import { apiClient, ApiClientError } from '../services/api';
import type { AgentRunResponse, TelemetryInsightsResponse } from '../types/api';
import { LoadingSpinner } from '../components/common/LoadingSpinner';
import { ErrorAlert } from '../components/common/ErrorAlert';
import { EmptyState } from '../components/common/EmptyState';

const PRESET_OBJECTIVES = [
  'Generate a comprehensive behavioural profile and productivity summary based on recent telemetry.',
  'Analyze deep work intervals, focus duration stability, and work session utilization patterns.',
  'Evaluate baseline metric stability and compare recent performance against 30-day baseline.',
  'Investigate cognitive fatigue markers and assess recovery/sleep hygiene metrics.',
];

const TIME_RANGE_DAYS: Record<'7D' | '14D' | '30D' | '90D', number> = {
  '7D': 7,
  '14D': 14,
  '30D': 30,
  '90D': 90,
};

const formatMetric = (val: number | null | undefined, digits: number = 1): string => {
  if (val === null || val === undefined || !Number.isFinite(val)) {
    return 'N/A';
  }
  return val.toFixed(digits);
};

const formatStatusBadge = (status: string): { label: string; className: string } => {
  switch (status) {
    case 'STABLE_VS_BASELINE':
      return {
        label: 'STABLE VS BASELINE',
        className: 'bg-emerald-500/10 text-emerald-500',
      };
    case 'ABOVE_BASELINE':
      return {
        label: 'ABOVE BASELINE',
        className: 'bg-indigo-500/10 text-indigo-400',
      };
    case 'BELOW_BASELINE':
      return {
        label: 'BELOW BASELINE',
        className: 'bg-amber-500/10 text-amber-500',
      };
    default:
      return {
        label: 'INSUFFICIENT SAMPLES',
        className: 'bg-slate-500/10 text-slate-400',
      };
  }
};

export const BehaviouralInsightsPage: React.FC = () => {
  const { user, loadingUser } = useAuth();
  const { isExplicitDemo, activePersona, activeTelemetry, setDemoMode } = useDemo();

  const [timeRange, setTimeRange] = useState<'7D' | '14D' | '30D' | '90D'>('14D');
  const [customStartDate, setCustomStartDate] = useState<string>('');
  const [customEndDate, setCustomEndDate] = useState<string>('');
  const [appliedDateFilter, setAppliedDateFilter] = useState<{ start?: string; end?: string } | null>(null);

  const [insights, setInsights] = useState<TelemetryInsightsResponse | null>(null);
  const [telemetryLoading, setTelemetryLoading] = useState<boolean>(false);
  const [telemetryError, setTelemetryError] = useState<string | null>(null);

  const [selectedObjective, setSelectedObjective] = useState(PRESET_OBJECTIVES[0]);
  const [customObjective, setCustomObjective] = useState(PRESET_OBJECTIVES[0]);
  const [queryExpanded, setQueryExpanded] = useState(false);
  const [agentLoading, setAgentLoading] = useState(false);
  const [agentError, setAgentError] = useState<string | null>(null);
  const [agentResult, setAgentResult] = useState<AgentRunResponse | null>(null);

  const fetchInsights = useCallback(async () => {
    if (isExplicitDemo || loadingUser) {
      return;
    }
    if (!user) {
      setInsights(null);
      setTelemetryError('Authenticated user session is required to load personal behavioural telemetry.');
      setTelemetryLoading(false);
      return;
    }

    setTelemetryLoading(true);
    setTelemetryError(null);
    try {
      const opts = appliedDateFilter
        ? { start_date: appliedDateFilter.start, end_date: appliedDateFilter.end }
        : { days: TIME_RANGE_DAYS[timeRange] };
      const response = await apiClient.getTelemetryInsights(opts);
      setInsights(response);
    } catch (err: unknown) {
      const msg =
        err instanceof ApiClientError
          ? err.message
          : err instanceof Error
            ? err.message
            : 'Failed to load persisted behavioural telemetry.';
      setInsights(null);
      setTelemetryError(msg);
    } finally {
      setTelemetryLoading(false);
    }
  }, [isExplicitDemo, loadingUser, user, timeRange, appliedDateFilter]);

  useEffect(() => {
    setAgentResult(null);
    setAgentError(null);
    if (isExplicitDemo) {
      setInsights(null);
      setTelemetryError(null);
      setTelemetryLoading(false);
      return;
    }
    void fetchInsights();
  }, [isExplicitDemo, user?.id, fetchInsights]);

  const handleSelectTimeRange = (r: '7D' | '14D' | '30D' | '90D') => {
    setAppliedDateFilter(null);
    setCustomStartDate('');
    setCustomEndDate('');
    setTimeRange(r);
  };

  const handleApplyDateFilter = (e: React.FormEvent) => {
    e.preventDefault();
    if (!customStartDate && !customEndDate) {
      setAppliedDateFilter(null);
      return;
    }
    setAppliedDateFilter({
      start: customStartDate || undefined,
      end: customEndDate || undefined,
    });
  };

  // Explicit Demo Mode derived data (only active when user explicitly enabled Demo Mode)
  const demoDisplayedTelemetry = useMemo(() => {
    const days = TIME_RANGE_DAYS[timeRange];
    return activeTelemetry.slice(-days);
  }, [activeTelemetry, timeRange]);

  const liveChartData = useMemo(() => {
    if (!insights || !insights.series) return [];
    return insights.series.map((d) => ({
      date: d.record_date.slice(5),
      focusHours: Number(d.focus_duration_hours.toFixed(2)),
      secondaryHours: Number(d.work_session_duration_hours.toFixed(2)),
      sleepHours: Number(d.sleep_hours.toFixed(2)),
      screenHours: Number(d.screen_time_hours.toFixed(2)),
      interruptions: d.interruption_count,
      productivityScore: Number(d.productivity_score.toFixed(1)),
    }));
  }, [insights]);

  const demoChartData = useMemo(() => {
    return demoDisplayedTelemetry.map((d) => ({
      date: d.date.slice(5),
      focusHours: Number(d.focusHours.toFixed(1)),
      secondaryHours: Number(d.meetingHours.toFixed(1)),
      sleepHours: Number(d.sleepHours.toFixed(1)),
      screenHours: Number(d.screenHours.toFixed(1)),
      interruptions: d.interruptions,
      productivityScore: Number(d.productivityScore.toFixed(0)),
    }));
  }, [demoDisplayedTelemetry]);

  const demoComparisonData = useMemo(() => {
    const b = activePersona.baseline;
    const recent = activeTelemetry.slice(-TIME_RANGE_DAYS[timeRange]);
    const recentFocus = recent.reduce((acc, d) => acc + d.focusHours, 0) / (recent.length || 1);
    const recentMeeting = recent.reduce((acc, d) => acc + d.meetingHours, 0) / (recent.length || 1);
    const recentSleep = recent.reduce((acc, d) => acc + d.sleepHours, 0) / (recent.length || 1);
    const recentScreen = recent.reduce((acc, d) => acc + d.screenHours, 0) / (recent.length || 1);

    return [
      { metric: 'Focus Duration (h)', unit: 'hours/day', baseline: Number(b.meanFocusHours.toFixed(1)), recent: Number(recentFocus.toFixed(1)) },
      { metric: 'Meeting Load (h)', unit: 'hours/day', baseline: Number(b.meanMeetingHours.toFixed(1)), recent: Number(recentMeeting.toFixed(1)) },
      { metric: 'Sleep Recovery (h)', unit: 'hours/day', baseline: Number(b.meanSleepHours.toFixed(1)), recent: Number(recentSleep.toFixed(1)) },
      { metric: 'Screen Exposure (h)', unit: 'hours/day', baseline: Number(b.meanScreenHours.toFixed(1)), recent: Number(recentScreen.toFixed(1)) },
    ];
  }, [activePersona, activeTelemetry, timeRange]);

  const activeChartData = isExplicitDemo ? demoChartData : liveChartData;
  const activeComparisonData = isExplicitDemo
    ? demoComparisonData
    : insights?.baseline_comparison || [];

  const currentSummary = useMemo(() => {
    if (agentResult) return agentResult.summary;
    if (isExplicitDemo) {
      const historyItem = activePersona.sampleAgentHistory?.[0];
      if (historyItem) return historyItem.summary;
      return `Synthetic demo baseline (${activePersona.name}) indicates an average focus duration of ${activePersona.baseline.meanFocusHours.toFixed(
        1
      )} hours/day and consistency score ${activePersona.baseline.stabilityIndex.toFixed(0)}%.`;
    }
    if (!insights || !insights.has_data) {
      return '';
    }
    const rangeLabel = insights.date_range
      ? `${insights.date_range.start} to ${insights.date_range.end}`
      : `last ${insights.window_days_requested} days`;
    return `Derived from ${insights.records_analyzed} persisted behavioural telemetry observation(s) covering ${rangeLabel} (${insights.data_source}). ${insights.limitations}`;
  }, [agentResult, isExplicitDemo, activePersona, insights]);

  const currentFindings = useMemo(() => {
    if (agentResult && agentResult.findings && agentResult.findings.length > 0) {
      return agentResult.findings;
    }
    if (isExplicitDemo) {
      return [
        `Demo focus duration averages ${activePersona.baseline.meanFocusHours.toFixed(1)} hours/day.`,
        `Demo meeting load averages ${activePersona.baseline.meanMeetingHours.toFixed(1)} hours/day.`,
        `Demo sleep duration averages ${activePersona.baseline.meanSleepHours.toFixed(1)} hours/night.`,
        `Demo interruption density averages ${activePersona.baseline.meanInterruptions.toFixed(1)} events/day.`,
      ];
    }
    return insights?.empirical_findings || [];
  }, [agentResult, isExplicitDemo, activePersona, insights]);

  const handleExecuteAnalysis = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!customObjective.trim() || agentLoading) return;

    setAgentLoading(true);
    setAgentError(null);
    try {
      // Never pass client-supplied user IDs for live authenticated telemetry;
      // backend derives principal strictly from the verified auth session.
      const payload = isExplicitDemo
        ? { goal: customObjective.trim(), target_user_id: user?.id }
        : { goal: customObjective.trim() };
      const response = await apiClient.runAgent(payload);
      setAgentResult(response);
    } catch (err: unknown) {
      const msg =
        err instanceof ApiClientError
          ? err.message
          : err instanceof Error
            ? err.message
            : 'Agent execution request failed';
      setAgentError(msg);
    } finally {
      setAgentLoading(false);
    }
  };

  const liveSummary = insights?.summary;
  const utilizationPct =
    liveSummary?.work_session_utilization !== null && liveSummary?.work_session_utilization !== undefined
      ? `${(liveSummary.work_session_utilization * 100).toFixed(0)}% util.`
      : 'Session Load';

  return (
    <div className="space-y-8">
      {/* Page Title & Context Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="inline-flex items-center space-x-2 px-3 py-1 rounded-full text-xs font-semibold bg-indigo-500/10 text-indigo-400 border border-indigo-500/20 mb-2">
            <BrainCircuit className="w-3.5 h-3.5" />
            <span>Autonomous Cognitive Twin Analytics</span>
          </div>
          <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-slate-900 dark:text-white">
            Behavioural Insights Workspace
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1 max-w-3xl">
            Inspect persisted longitudinal telemetry signals, period-scoped behavioural averages,
            and non-clinical empirical work patterns.
          </p>
        </div>

        {/* Explicit Data Source Context Pill */}
        <div className="flex items-center space-x-3 px-3.5 py-2.5 rounded-xl bg-slate-100 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-xs">
          <Layers className="w-4 h-4 text-indigo-500 shrink-0" />
          <div>
            <div className="font-semibold text-slate-700 dark:text-slate-300">
              {isExplicitDemo
                ? `${activePersona.name} (Synthetic Demo)`
                : user?.display_name || user?.email || user?.username || 'Authenticated Account'}
            </div>
            <div className="text-[11px] font-mono text-slate-400">
              {isExplicitDemo
                ? 'synthetic_demo_telemetry · Deterministic 90D Fixture'
                : insights?.has_data
                  ? `Live Account Telemetry · ${insights.data_source}`
                  : telemetryLoading
                    ? 'Fetching persisted telemetry...'
                    : 'Live Account · No Persisted Telemetry'}
            </div>
          </div>
          {isExplicitDemo && (
            <button
              type="button"
              onClick={() => setDemoMode(false)}
              className="ml-2 px-2 py-1 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-[11px] font-semibold transition"
            >
              Use Live Data
            </button>
          )}
        </div>
      </div>

      {agentError && <ErrorAlert title="Analysis Request Notice" message={agentError} />}

      {/* Live Mode States: Loading / Error / Empty */}
      {!isExplicitDemo && (loadingUser || telemetryLoading) && (
        <LoadingSpinner message="Loading persisted behavioural telemetry..." fullHeight />
      )}

      {!isExplicitDemo && !loadingUser && !telemetryLoading && telemetryError && (
        <ErrorAlert
          title="Unable to Load Behavioural Telemetry"
          message={telemetryError}
          onRetry={() => void fetchInsights()}
        />
      )}

      {!isExplicitDemo && !loadingUser && !telemetryLoading && !telemetryError && (!insights || !insights.has_data) && (
        <div className="space-y-4">
          {insights && insights.total_available_records > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-3 p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-xs">
              <div className="text-slate-600 dark:text-slate-300">
                Available account records: {insights.available_date_range?.start} to{' '}
                {insights.available_date_range?.end} ({insights.total_available_records} total)
              </div>
              <button
                type="button"
                onClick={() => handleSelectTimeRange('90D')}
                className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white font-semibold transition"
              >
                Reset Filter (Last 90D)
              </button>
            </div>
          )}
          <EmptyState
            title="No Persisted Behavioural Telemetry"
            description={
              insights?.limitations ||
              'No behavioural telemetry observations are stored for your account in this window. Ingest daily observations via the telemetry API to inspect personal insights.'
            }
            action={{
              label: 'Refresh Telemetry',
              onClick: () => void fetchInsights(),
            }}
          />
        </div>
      )}

      {/* Main Analytics Content: Rendered ONLY when Explicit Demo OR Real User Telemetry Exists */}
      {(isExplicitDemo || (!loadingUser && !telemetryLoading && !telemetryError && insights?.has_data)) && (
        <>
          {/* KPI Ribbon: High-Value Summary Indicators */}
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4">
            <div className="p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-xs">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                Focus Duration
              </div>
              <div className="mt-2 text-2xl font-bold text-slate-900 dark:text-white">
                {isExplicitDemo
                  ? activePersona.baseline.meanFocusHours.toFixed(1)
                  : formatMetric(liveSummary?.focus_duration_hours, 1)}{' '}
                <span className="text-xs font-normal text-slate-400">h/day</span>
              </div>
              <div className="mt-1 text-[11px] text-emerald-500 font-medium">
                {isExplicitDemo ? 'Demo Baseline' : `${timeRange} Mean`}
              </div>
            </div>

            <div className="p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-xs">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                {isExplicitDemo ? 'Meeting Time' : 'Work Session'}
              </div>
              <div className="mt-2 text-2xl font-bold text-slate-900 dark:text-white">
                {isExplicitDemo
                  ? activePersona.baseline.meanMeetingHours.toFixed(1)
                  : formatMetric(liveSummary?.work_session_duration_hours, 1)}{' '}
                <span className="text-xs font-normal text-slate-400">h/day</span>
              </div>
              <div className="mt-1 text-[11px] text-slate-400">
                {isExplicitDemo ? 'Daily Calendar Load' : utilizationPct}
              </div>
            </div>

            <div className="p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-xs">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                Sleep Time
              </div>
              <div className="mt-2 text-2xl font-bold text-slate-900 dark:text-white">
                {isExplicitDemo
                  ? activePersona.baseline.meanSleepHours.toFixed(1)
                  : formatMetric(liveSummary?.sleep_hours, 1)}{' '}
                <span className="text-xs font-normal text-slate-400">h/day</span>
              </div>
              <div className="mt-1 text-[11px] text-indigo-400">Rest & Recovery</div>
            </div>

            <div className="p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-xs">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                Screen Time
              </div>
              <div className="mt-2 text-2xl font-bold text-slate-900 dark:text-white">
                {isExplicitDemo
                  ? activePersona.baseline.meanScreenHours.toFixed(1)
                  : formatMetric(liveSummary?.screen_time_hours, 1)}{' '}
                <span className="text-xs font-normal text-slate-400">h/day</span>
              </div>
              <div className="mt-1 text-[11px] text-slate-400">Total Display Active</div>
            </div>

            <div className="p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-xs">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                Interruptions
              </div>
              <div className="mt-2 text-2xl font-bold text-slate-900 dark:text-white">
                {isExplicitDemo
                  ? activePersona.baseline.meanInterruptions.toFixed(1)
                  : formatMetric(liveSummary?.interruption_count, 1)}{' '}
                <span className="text-xs font-normal text-slate-400">/day</span>
              </div>
              <div className="mt-1 text-[11px] text-amber-500 font-medium">Context Switches</div>
            </div>

            <div className="p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-xs">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                {isExplicitDemo ? 'Pattern Consistency' : 'Productivity Score'}
              </div>
              <div className="mt-2 text-2xl font-bold text-slate-900 dark:text-white">
                {isExplicitDemo
                  ? `${activePersona.baseline.stabilityIndex.toFixed(0)}%`
                  : `${formatMetric(liveSummary?.productivity_score, 1)}`}
                {!isExplicitDemo && <span className="text-xs font-normal text-slate-400"> pts</span>}
              </div>
              <div className="mt-1 text-[11px] text-cyan-400 font-medium">
                {isExplicitDemo
                  ? 'Routine Consistency'
                  : liveSummary?.task_completion_rate !== null &&
                    liveSummary?.task_completion_rate !== undefined
                    ? `Task Comp: ${(liveSummary.task_completion_rate * 100).toFixed(0)}%`
                    : 'Task Comp: N/A'}
              </div>
            </div>
          </div>

          {/* Main Visualizations Grid */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            {/* Longitudinal Telemetry Time-Series */}
            <div className="lg:col-span-2 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-4">
                <div>
                  <h2 className="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
                    <Activity className="w-5 h-5 text-indigo-500" />
                    Longitudinal Behavioural Telemetry
                  </h2>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                    {isExplicitDemo
                      ? 'Synthetic daily focus duration versus meeting load.'
                      : `Persisted observations (${insights?.date_range?.start} to ${insights?.date_range?.end} · ${insights?.records_analyzed} days): focus duration vs work session duration.`}
                  </p>
                </div>

                {/* Time-Range Selector */}
                <div className="flex items-center space-x-1 p-1 bg-slate-100 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 rounded-xl text-xs">
                  {(['7D', '14D', '30D', '90D'] as const).map((r) => (
                    <button
                      key={r}
                      type="button"
                      onClick={() => handleSelectTimeRange(r)}
                      className={`px-3 py-1 rounded-lg font-medium transition ${!appliedDateFilter && timeRange === r
                        ? 'bg-indigo-600 text-white shadow-xs'
                        : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                        }`}
                    >
                      {r}
                    </button>
                  ))}
                </div>
              </div>

              {!isExplicitDemo && (
                <form
                  onSubmit={handleApplyDateFilter}
                  className="flex flex-wrap items-center gap-2 mb-4 text-xs text-slate-500 dark:text-slate-400"
                >
                  <Calendar className="w-3.5 h-3.5 text-indigo-400" />
                  <label htmlFor="insights-start-date" className="sr-only">
                    Start Date
                  </label>
                  <input
                    id="insights-start-date"
                    type="date"
                    value={customStartDate}
                    onChange={(e) => setCustomStartDate(e.target.value)}
                    className="px-2 py-1 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-slate-800 dark:text-slate-200"
                  />
                  <span>to</span>
                  <label htmlFor="insights-end-date" className="sr-only">
                    End Date
                  </label>
                  <input
                    id="insights-end-date"
                    type="date"
                    value={customEndDate}
                    onChange={(e) => setCustomEndDate(e.target.value)}
                    className="px-2 py-1 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-slate-800 dark:text-slate-200"
                  />
                  <button
                    type="submit"
                    className="px-2.5 py-1 rounded-lg bg-slate-200 dark:bg-slate-800 hover:bg-indigo-600 hover:text-white font-medium transition"
                  >
                    Apply Range
                  </button>
                  {appliedDateFilter && (
                    <button
                      type="button"
                      onClick={() => handleSelectTimeRange(timeRange)}
                      className="px-2 py-1 text-indigo-400 hover:underline"
                    >
                      Clear
                    </button>
                  )}
                </form>
              )}

              <div className="h-72 w-full">
                <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                  <AreaChart data={activeChartData} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                    <defs>
                      <linearGradient id="focusGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#6366f1" stopOpacity={0.4} />
                        <stop offset="95%" stopColor="#6366f1" stopOpacity={0.0} />
                      </linearGradient>
                      <linearGradient id="meetingGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#06b6d4" stopOpacity={0.3} />
                        <stop offset="95%" stopColor="#06b6d4" stopOpacity={0.0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.2} />
                    <XAxis dataKey="date" tick={{ fontSize: 11, fill: '#64748b' }} />
                    <YAxis tick={{ fontSize: 11, fill: '#64748b' }} unit="h" />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#0f172a',
                        border: '1px solid #334155',
                        borderRadius: '8px',
                        color: '#f8fafc',
                        fontSize: '12px',
                      }}
                      formatter={(val: unknown) => [`${Number(val).toFixed(1)} hrs`, '']}
                    />
                    <Legend wrapperStyle={{ fontSize: '12px', paddingTop: '10px' }} />
                    <Area
                      type="monotone"
                      dataKey="focusHours"
                      name="Focus Duration"
                      stroke="#6366f1"
                      strokeWidth={2}
                      fillOpacity={1}
                      fill="url(#focusGrad)"
                      isAnimationActive={false}
                    />
                    <Area
                      type="monotone"
                      dataKey="secondaryHours"
                      name={isExplicitDemo ? 'Meeting Duration' : 'Work Session Duration'}
                      stroke="#06b6d4"
                      strokeWidth={2}
                      fillOpacity={1}
                      fill="url(#meetingGrad)"
                      isAnimationActive={false}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* Baseline vs Recent Comparison Chart */}
            <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs flex flex-col">
              <div className="mb-4">
                <h2 className="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
                  <BarChart2 className="w-5 h-5 text-indigo-500" />
                  Baseline vs Selected Window
                </h2>
                <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                  30-day baseline benchmark compared against the selected {appliedDateFilter ? 'date range' : timeRange} window.
                </p>
              </div>

              <div className="h-64 w-full flex-1">
                <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                  <BarChart data={activeComparisonData} margin={{ top: 10, right: 10, left: -20, bottom: 20 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.2} />
                    <XAxis
                      dataKey="metric"
                      tick={{ fontSize: 10, fill: '#64748b' }}
                      interval={0}
                      angle={-15}
                      textAnchor="end"
                    />
                    <YAxis tick={{ fontSize: 11, fill: '#64748b' }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#0f172a',
                        border: '1px solid #334155',
                        borderRadius: '8px',
                        color: '#f8fafc',
                        fontSize: '12px',
                      }}
                      formatter={(val: unknown) => [`${Number(val).toFixed(1)} hrs`, '']}
                    />
                    <Legend wrapperStyle={{ fontSize: '11px', paddingTop: '10px' }} />
                    <Bar dataKey="baseline" name="30D Baseline" fill="#94a3b8" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                    <Bar
                      dataKey="recent"
                      name={isExplicitDemo ? `Demo ${timeRange}` : `Selected ${appliedDateFilter ? 'Window' : timeRange}`}
                      fill="#6366f1"
                      radius={[4, 4, 0, 0]}
                      isAnimationActive={false}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>

              <div className="mt-3 text-[11px] text-slate-400 border-t border-slate-100 dark:border-slate-800 pt-2">
                {isExplicitDemo
                  ? 'Values calibrated from deterministic synthetic demo fixtures.'
                  : `Derived from persisted telemetry (${insights?.data_source || 'unknown'}).`}
              </div>
            </div>
          </div>

          {/* Cognitive Twin Synthesis & Findings Report */}
          <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs space-y-6">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-100 dark:border-slate-800 pb-4">
              <div className="flex items-center space-x-2.5">
                <Sparkles className="w-5 h-5 text-indigo-500" />
                <div>
                  <h3 className="text-base font-bold text-slate-900 dark:text-white">
                    {agentResult ? 'Cognitive Twin Agent Synthesis' : 'Behavioural Telemetry Synthesis'}
                  </h3>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    {agentResult
                      ? 'LangGraph agent synthesis grounded in executed backend telemetry tools.'
                      : 'Descriptive non-clinical summary computed from your persisted behavioural records.'}
                  </p>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="inline-flex items-center space-x-1.5 px-2.5 py-1 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 font-medium">
                  <ShieldCheck className="w-3.5 h-3.5" />
                  <span>
                    {agentResult
                      ? agentResult.verification?.is_verified
                        ? 'Verified Evidence'
                        : 'Unverified / Partial'
                      : isExplicitDemo
                        ? 'Demo Fixture'
                        : `Source: ${insights?.data_source}`}
                  </span>
                </span>
                {agentResult ? (
                  <span className="font-mono text-slate-400 bg-slate-100 dark:bg-slate-800 px-2 py-0.5 rounded text-[11px]">
                    Latency: {(agentResult.execution_latency * 1000).toFixed(0)}ms
                  </span>
                ) : (
                  !isExplicitDemo &&
                  insights && (
                    <span className="font-mono text-slate-400 bg-slate-100 dark:bg-slate-800 px-2 py-0.5 rounded text-[11px]">
                      Completeness: {(insights.data_completeness * 100).toFixed(0)}%
                    </span>
                  )
                )}
              </div>
            </div>

            {/* Synthesis Text */}
            <div className="text-sm text-slate-700 dark:text-slate-300 leading-relaxed bg-slate-50 dark:bg-slate-950/60 p-4 rounded-xl border border-slate-200/60 dark:border-slate-800">
              {currentSummary}
            </div>

            {/* Structured Findings Grid */}
            <div>
              <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 mb-3 flex items-center gap-1.5">
                <BarChart2 className="w-4 h-4 text-indigo-400" />
                <span>Structured Empirical Findings ({currentFindings.length})</span>
              </h4>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {currentFindings.map((finding, idx) => (
                  <div
                    key={idx}
                    className="p-3.5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/80 text-xs flex items-start space-x-2.5"
                  >
                    <span className="w-5 h-5 rounded-full bg-indigo-500/10 text-indigo-400 font-bold flex items-center justify-center shrink-0 text-[10px]">
                      {idx + 1}
                    </span>
                    <span className="text-slate-700 dark:text-slate-300 leading-relaxed">{finding}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Feature Distribution Summary Table */}
          <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs">
            <h3 className="text-base font-bold text-slate-900 dark:text-white mb-1">
              Feature Distribution & Covariate Summary
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400 mb-4">
              {isExplicitDemo
                ? 'Deterministic demo metrics summary.'
                : 'Backend-aggregated descriptive means and sample standard deviations from persisted daily observations.'}
            </p>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 dark:bg-slate-950 text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-800">
                  <tr>
                    <th className="px-4 py-3 font-semibold">Behavioural Metric</th>
                    <th className="px-4 py-3 font-semibold">Baseline Mean</th>
                    <th className="px-4 py-3 font-semibold">
                      Selected Mean ({isExplicitDemo ? '14D' : appliedDateFilter ? 'Custom' : timeRange})
                    </th>
                    <th className="px-4 py-3 font-semibold">Observed Std Dev</th>
                    <th className="px-4 py-3 font-semibold">Unit</th>
                    <th className="px-4 py-3 font-semibold">Signal Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800 text-slate-700 dark:text-slate-300">
                  {isExplicitDemo ? (
                    <>
                      <tr>
                        <td className="px-4 py-3 font-medium">Daily Focus Duration</td>
                        <td className="px-4 py-3 font-mono">{activePersona.baseline.meanFocusHours.toFixed(1)}</td>
                        <td className="px-4 py-3 font-mono">
                          {(
                            demoDisplayedTelemetry.reduce((a, b) => a + b.focusHours, 0) /
                            (demoDisplayedTelemetry.length || 1)
                          ).toFixed(1)}
                        </td>
                        <td className="px-4 py-3 text-slate-400 font-mono">Demo Fixture</td>
                        <td className="px-4 py-3 text-slate-400">hours/day</td>
                        <td className="px-4 py-3">
                          <span className="inline-flex px-2 py-0.5 rounded-full text-[10px] font-semibold bg-indigo-500/10 text-indigo-400">
                            DEMO FIXTURE
                          </span>
                        </td>
                      </tr>
                      <tr>
                        <td className="px-4 py-3 font-medium">Meeting Duration Exposure</td>
                        <td className="px-4 py-3 font-mono">{activePersona.baseline.meanMeetingHours.toFixed(1)}</td>
                        <td className="px-4 py-3 font-mono">
                          {(
                            demoDisplayedTelemetry.reduce((a, b) => a + b.meetingHours, 0) /
                            (demoDisplayedTelemetry.length || 1)
                          ).toFixed(1)}
                        </td>
                        <td className="px-4 py-3 text-slate-400 font-mono">Demo Fixture</td>
                        <td className="px-4 py-3 text-slate-400">hours/day</td>
                        <td className="px-4 py-3">
                          <span className="inline-flex px-2 py-0.5 rounded-full text-[10px] font-semibold bg-indigo-500/10 text-indigo-400">
                            DEMO FIXTURE
                          </span>
                        </td>
                      </tr>
                    </>
                  ) : (
                    (insights?.feature_metrics || []).map((fm) => {
                      const badge = formatStatusBadge(fm.signal_status);
                      return (
                        <tr key={fm.key}>
                          <td className="px-4 py-3 font-medium">{fm.label}</td>
                          <td className="px-4 py-3 font-mono">{formatMetric(fm.baseline_mean, 2)}</td>
                          <td className="px-4 py-3 font-mono">{formatMetric(fm.period_mean, 2)}</td>
                          <td className="px-4 py-3 text-slate-400 font-mono">
                            {fm.observed_std !== null && fm.observed_std !== undefined
                              ? `±${fm.observed_std.toFixed(2)}`
                              : 'N/A (n<2)'}
                          </td>
                          <td className="px-4 py-3 text-slate-400">{fm.unit}</td>
                          <td className="px-4 py-3">
                            <span
                              className={`inline-flex px-2 py-0.5 rounded-full text-[10px] font-semibold ${badge.className}`}
                            >
                              {badge.label}
                            </span>
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {/* Collapsible Custom Analysis Formulation */}
          <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-xs overflow-hidden">
            <button
              type="button"
              onClick={() => setQueryExpanded((prev) => !prev)}
              className="w-full px-6 py-4 flex items-center justify-between text-left hover:bg-slate-50 dark:hover:bg-slate-800/50 transition"
            >
              <div className="flex items-center space-x-3">
                <Terminal className="w-5 h-5 text-indigo-500" />
                <div>
                  <div className="text-sm font-bold text-slate-900 dark:text-white">
                    Formulate Custom Analytical Inquiry
                  </div>
                  <div className="text-xs text-slate-500 dark:text-slate-400">
                    Dispatch ad-hoc reasoning queries directly to the LangGraph autonomous agent.
                  </div>
                </div>
              </div>
              {queryExpanded ? (
                <ChevronUp className="w-5 h-5 text-slate-400" />
              ) : (
                <ChevronDown className="w-5 h-5 text-slate-400" />
              )}
            </button>

            {queryExpanded && (
              <div className="p-6 border-t border-slate-100 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-950/40">
                <form onSubmit={handleExecuteAnalysis} className="space-y-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                      Preset Analytical Inquiries
                    </label>
                    <select
                      value={selectedObjective}
                      onChange={(e) => {
                        setSelectedObjective(e.target.value);
                        setCustomObjective(e.target.value);
                      }}
                      className="w-full px-3 py-2 text-xs rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
                    >
                      {PRESET_OBJECTIVES.map((obj, i) => (
                        <option key={i} value={obj}>
                          {obj}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                      Agent Inquiry Contract (Natural Language Goal)
                    </label>
                    <textarea
                      rows={3}
                      value={customObjective}
                      onChange={(e) => setCustomObjective(e.target.value)}
                      className="w-full px-3 py-2 text-xs rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
                      placeholder="Enter objective for the cognitive twin agent..."
                    />
                  </div>

                  <div className="flex items-center justify-between pt-2">
                    <span className="text-xs text-slate-400 flex items-center gap-1.5">
                      <Info className="w-3.5 h-3.5" />
                      Authenticated Session: {user?.display_name || user?.email || user?.username || 'Active Account'}
                    </span>

                    <button
                      type="submit"
                      disabled={agentLoading || !customObjective.trim()}
                      className="inline-flex items-center space-x-2 px-4 py-2 text-xs font-semibold rounded-xl text-white bg-indigo-600 hover:bg-indigo-500 shadow-md shadow-indigo-600/30 transition disabled:opacity-50"
                    >
                      {agentLoading ? (
                        <>
                          <LoadingSpinner size="sm" />
                          <span>Synthesizing Telemetry...</span>
                        </>
                      ) : (
                        <>
                          <Send className="w-3.5 h-3.5" />
                          <span>Execute Agent Inquiry</span>
                        </>
                      )}
                    </button>
                  </div>
                </form>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
};
