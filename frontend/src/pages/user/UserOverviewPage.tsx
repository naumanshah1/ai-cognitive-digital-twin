import React, { useState, useEffect, useCallback, useMemo } from 'react';
import { Link } from 'react-router-dom';
import {
  BrainCircuit,
  Activity,
  Sparkles,
  Sliders,
  Bot,
  ArrowRight,
  CheckCircle2,
  Play,
  Layers,
  Clock,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { useDemo } from '../../context/DemoContext';
import { api, ApiClientError } from '../../services/api';
import type {
  HistoryItem,
  AgentRunResponse,
  TelemetryInsightsResponse,
  TelemetryFeatureMetricItem,
} from '../../types/api';
import { LoadingSpinner } from '../../components/common/LoadingSpinner';
import { ErrorAlert } from '../../components/common/ErrorAlert';
import { EmptyState } from '../../components/common/EmptyState';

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

const formatPct = (ratio: number | null | undefined): string => {
  if (ratio === null || ratio === undefined || !Number.isFinite(ratio)) {
    return 'N/A';
  }
  return `${(ratio * 100).toFixed(0)}%`;
};

const formatBaselineDelta = (
  metric: TelemetryFeatureMetricItem | undefined,
  insights: TelemetryInsightsResponse | null,
  unitSuffix: string
): string => {
  if (!metric || !insights) return 'No Baseline';
  if (metric.sample_count < 2 || metric.period_mean === null || metric.period_mean === undefined) {
    return 'Insufficient Samples';
  }
  if (metric.baseline_mean === null || metric.baseline_mean === undefined) {
    return 'No 30D Baseline';
  }
  if (insights.total_available_records <= insights.records_analyzed) {
    return 'Full Window Shown';
  }
  const diff = metric.period_mean - metric.baseline_mean;
  const sign = diff > 0 ? '+' : '';
  return `${sign}${diff.toFixed(1)}${unitSuffix} vs 30D`;
};

const formatSignalLabel = (status: string | undefined): { label: string; colorClass: string } => {
  switch (status) {
    case 'STABLE_VS_BASELINE':
      return { label: 'Routine Stable', colorClass: 'text-emerald-400' };
    case 'ABOVE_BASELINE':
      return { label: 'Above Baseline', colorClass: 'text-indigo-400' };
    case 'BELOW_BASELINE':
      return { label: 'Below Baseline', colorClass: 'text-amber-400' };
    default:
      return { label: 'Insufficient Data', colorClass: 'text-slate-400' };
  }
};

export const UserOverviewPage: React.FC = () => {
  const { user, loadingUser } = useAuth();
  const { isExplicitDemo, activePersona, activeTelemetry, setDemoMode } = useDemo();

  const [timeRange, setTimeRange] = useState<'7D' | '14D' | '30D' | '90D'>('14D');
  const [insights, setInsights] = useState<TelemetryInsightsResponse | null>(null);
  const [recentRuns, setRecentRuns] = useState<HistoryItem[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [telemetryRefreshing, setTelemetryRefreshing] = useState<boolean>(false);
  const [telemetryError, setTelemetryError] = useState<string | null>(null);
  const [historyError, setHistoryError] = useState<string | null>(null);

  const [quickRunning, setQuickRunning] = useState(false);
  const [quickResult, setQuickResult] = useState<AgentRunResponse | null>(null);
  const [quickError, setQuickError] = useState<string | null>(null);

  const loadPersonalData = useCallback(
    async (opts: { backgroundTelemetry?: boolean } = {}) => {
      if (loadingUser) return;

      if (!user) {
        setInsights(null);
        setRecentRuns([]);
        setTelemetryError('Authenticated user session is required to load personal overview data.');
        setLoading(false);
        setTelemetryRefreshing(false);
        return;
      }

      if (opts.backgroundTelemetry) {
        setTelemetryRefreshing(true);
      } else {
        setLoading(true);
      }
      setTelemetryError(null);
      setHistoryError(null);

      const historyPromise = api
        .getExecutionHistory({ limit: 5 })
        .then((res) => {
          setRecentRuns(res.items || []);
        })
        .catch(() => {
          setRecentRuns([]);
          setHistoryError('Recent inquiry history is temporarily unavailable.');
        });

      const telemetryPromise = isExplicitDemo
        ? Promise.resolve()
        : api
          .getTelemetryInsights({ days: TIME_RANGE_DAYS[timeRange] })
          .then((res) => {
            setInsights(res);
          })
          .catch((err: unknown) => {
            const msg =
              err instanceof ApiClientError
                ? err.message
                : err instanceof Error
                  ? err.message
                  : 'Persisted behavioural telemetry is temporarily unavailable.';
            setInsights(null);
            setTelemetryError(msg);
          });

      await Promise.all([historyPromise, telemetryPromise]);
      setLoading(false);
      setTelemetryRefreshing(false);
    },
    [loadingUser, user, isExplicitDemo, timeRange]
  );

  useEffect(() => {
    setQuickResult(null);
    setQuickError(null);
    void loadPersonalData();
  }, [user?.id, isExplicitDemo, timeRange, loadPersonalData]);

  const handleQuickBaseline = async () => {
    setQuickRunning(true);
    setQuickError(null);
    try {
      // Never supply client target_user_id; backend derives principal from verified auth session
      const result = await api.runAgent({
        goal: 'Generate a personal behavioural overview and evaluate current baseline stability.',
      });
      setQuickResult(result);
      void loadPersonalData({ backgroundTelemetry: true });
    } catch (err: unknown) {
      const msg =
        err instanceof ApiClientError
          ? err.message
          : 'Unable to run behavioural analysis at this moment. Please check back shortly.';
      setQuickError(msg);
    } finally {
      setQuickRunning(false);
    }
  };

  const featureMap = useMemo(() => {
    const map: Record<string, TelemetryFeatureMetricItem> = {};
    for (const item of insights?.feature_metrics || []) {
      map[item.key] = item;
    }
    return map;
  }, [insights]);

  const liveSummary = insights?.summary;
  const focusMetric = featureMap['focus_duration_hours'];
  const prodMetric = featureMap['productivity_score'];
  const interrMetric = featureMap['interruption_count'];
  const focusSignal = formatSignalLabel(focusMetric?.signal_status);

  const liveSeries = useMemo(() => {
    if (!insights?.series) return [];
    const maxDays = TIME_RANGE_DAYS[timeRange];
    return insights.series.slice(-maxDays);
  }, [insights, timeRange]);

  const demoSeries = useMemo(() => {
    const maxDays = TIME_RANGE_DAYS[timeRange];
    return activeTelemetry.slice(-maxDays);
  }, [activeTelemetry, timeRange]);

  const maxBarHours = useMemo(() => {
    if (isExplicitDemo) {
      const vals = demoSeries.flatMap((d) => [d.focusHours, d.meetingHours]);
      return Math.max(9, ...vals);
    }
    const vals = liveSeries.flatMap((d) => [d.focus_duration_hours, d.work_session_duration_hours]);
    return Math.max(9, ...vals);
  }, [isExplicitDemo, demoSeries, liveSeries]);

  if (!isExplicitDemo && (loadingUser || (loading && !insights && !telemetryError))) {
    return <LoadingSpinner message="Loading your personal behavioural twin..." fullHeight />;
  }

  const hasLiveData = Boolean(insights?.has_data && (insights?.records_analyzed ?? 0) > 0);

  return (
    <div className="space-y-8">
      {/* Welcome Banner */}
      <div className="relative overflow-hidden rounded-2xl bg-gradient-to-r from-indigo-900/60 via-slate-900 to-slate-900 border border-indigo-800/40 p-6 sm:p-8 shadow-xl">
        <div className="flex flex-col lg:flex-row lg:items-start lg:justify-between gap-4">
          <div className="max-w-3xl">
            <div className="inline-flex items-center space-x-2 px-3 py-1 rounded-full text-xs font-semibold bg-indigo-500/20 text-indigo-300 border border-indigo-500/30 mb-3">
              <BrainCircuit className="w-3.5 h-3.5 text-indigo-400" />
              <span>
                {isExplicitDemo
                  ? `Synthetic Demo Preview · ${activePersona.name}`
                  : hasLiveData
                    ? `Personal Behavioural Twin Active · ${insights?.data_source}`
                    : 'Personal Behavioural Twin · Awaiting Telemetry'}
              </span>
            </div>
            <h1 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">
              Welcome back, {user?.display_name || user?.username || 'Explorer'}
            </h1>
            <p className="mt-2 text-sm text-slate-300 leading-relaxed">
              Your cognitive twin monitors persisted daily behavioural signals, summarizes productivity and
              recovery patterns across your selected window, and evaluates non-clinical shifts against your
              personal baseline.
            </p>

            <div className="mt-6 flex flex-wrap items-center gap-3">
              <button
                type="button"
                onClick={handleQuickBaseline}
                disabled={quickRunning}
                className="inline-flex items-center px-4 py-2.5 rounded-xl text-xs font-semibold text-white bg-indigo-600 hover:bg-indigo-500 shadow-md shadow-indigo-600/30 transition disabled:opacity-50"
              >
                {quickRunning ? (
                  <>
                    <span className="w-3.5 h-3.5 border-2 border-white/30 border-t-white rounded-full animate-spin mr-2" />
                    Synthesizing Baseline...
                  </>
                ) : (
                  <>
                    <Play className="w-3.5 h-3.5 mr-2" />
                    Run Baseline Analysis
                  </>
                )}
              </button>
              <Link
                to="/app/simulation"
                className="inline-flex items-center px-4 py-2.5 rounded-xl text-xs font-medium text-slate-200 bg-slate-800/80 hover:bg-slate-700/80 border border-slate-700 transition"
              >
                <Sliders className="w-3.5 h-3.5 mr-2 text-cyan-400" />
                What-if Simulation
              </Link>
              <Link
                to="/app/agent"
                className="inline-flex items-center px-4 py-2.5 rounded-xl text-xs font-medium text-slate-200 bg-slate-800/80 hover:bg-slate-700/80 border border-slate-700 transition"
              >
                <Bot className="w-3.5 h-3.5 mr-2 text-indigo-400" />
                Agent Workspace
              </Link>
              {isExplicitDemo && (
                <button
                  type="button"
                  onClick={() => setDemoMode(false)}
                  className="inline-flex items-center px-3.5 py-2.5 rounded-xl text-xs font-semibold text-emerald-300 bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/30 transition"
                >
                  Use Live Data
                </button>
              )}
            </div>
          </div>

          {/* Data Freshness & Provenance Context Pill */}
          <div className="shrink-0 rounded-xl bg-slate-950/70 border border-slate-800 px-4 py-3 text-xs text-slate-300 space-y-1.5 min-w-[230px]">
            <div className="flex items-center gap-2 font-semibold text-white">
              <Layers className="w-4 h-4 text-indigo-400" />
              <span>{isExplicitDemo ? 'Synthetic Demo Mode' : 'Live Account Data'}</span>
            </div>
            {isExplicitDemo ? (
              <div className="text-[11px] font-mono text-cyan-300">
                synthetic_demo_telemetry · 90D Fixture
              </div>
            ) : (
              <>
                <div className="text-[11px] font-mono text-slate-400">
                  Records: {insights ? `${insights.records_analyzed} in ${timeRange} (${insights.total_available_records} total)` : '0'}
                </div>
                <div className="text-[11px] text-slate-400 flex items-center gap-1.5">
                  <Clock className="w-3.5 h-3.5 text-slate-500" />
                  <span>
                    Last updated: {insights?.available_date_range?.end || insights?.date_range?.end || 'No records yet'}
                  </span>
                </div>
              </>
            )}
          </div>
        </div>
      </div>

      {quickError && <ErrorAlert title="Baseline Analysis Notice" message={quickError} />}

      {/* Quick Agent Run Notification */}
      {quickResult && (
        <div className="rounded-xl bg-slate-900 border border-indigo-500/30 p-5 shadow-lg">
          <div className="flex items-center justify-between gap-2 mb-2">
            <div className="flex items-center space-x-2 text-indigo-400 font-semibold text-xs">
              <CheckCircle2 className="w-4 h-4 text-emerald-400" />
              <span>Latest Twin Insight Synthesized</span>
            </div>
            {quickResult.data_source && (
              <span className="text-[11px] font-mono text-slate-400">
                Source: {quickResult.data_source}
              </span>
            )}
          </div>
          <p className="text-sm text-slate-200 font-medium mb-2">{quickResult.summary}</p>
          {quickResult.findings && quickResult.findings.length > 0 && (
            <ul className="text-xs text-slate-400 space-y-1 list-disc pl-5">
              {quickResult.findings.slice(0, 3).map((f, i) => (
                <li key={i}>{f}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      {/* Live Mode Error / Empty Telemetry Handling (never substitutes demo fixtures) */}
      {!isExplicitDemo && telemetryError && (
        <ErrorAlert
          title="Unable to Load Personal Telemetry"
          message={telemetryError}
          onRetry={() => void loadPersonalData()}
        />
      )}

      {!isExplicitDemo && !telemetryError && !hasLiveData && (
        <EmptyState
          title="No Persisted Behavioural Telemetry"
          description={
            insights?.limitations ||
            'No persisted behavioural observations are stored for your account yet. Ingest daily observations via the telemetry API to view personal trends and baselines.'
          }
          action={{
            label: 'Refresh Overview',
            onClick: () => void loadPersonalData(),
          }}
        />
      )}

      {/* Behavioural Dashboard Cards & Trends: rendered ONLY in Explicit Demo OR when real telemetry exists */}
      {(isExplicitDemo || hasLiveData) && (
        <>
          {/* Behavioral Signals Grid */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            {/* Card 1: Productivity & Work / Focus Core */}
            <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs">
              <div className="flex items-center justify-between text-slate-500 dark:text-slate-400 mb-3">
                <span className="text-xs font-semibold uppercase tracking-wider">
                  {isExplicitDemo ? 'Work Pattern Consistency' : 'Productivity & Focus'}
                </span>
                <BrainCircuit className="w-4 h-4 text-indigo-500" />
              </div>
              <p className="text-3xl font-extrabold text-slate-900 dark:text-white">
                {isExplicitDemo
                  ? `${activePersona.baseline.stabilityIndex.toFixed(0)}% Consistent`
                  : `${formatMetric(liveSummary?.productivity_score, 1)} / 100`}
              </p>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-2">
                {isExplicitDemo ? (
                  <>
                    Focus Trend:{' '}
                    <strong className="text-slate-900 dark:text-white">
                      {activePersona.baseline.meanFocusHours.toFixed(1)} hrs/day
                    </strong>{' '}
                    • Meeting Time:{' '}
                    <strong className="text-slate-900 dark:text-white">
                      {activePersona.baseline.meanMeetingHours.toFixed(1)} hrs/day
                    </strong>
                    .
                  </>
                ) : (
                  <>
                    Focus:{' '}
                    <strong className="text-slate-900 dark:text-white">
                      {formatMetric(liveSummary?.focus_duration_hours, 1)} h/day
                    </strong>{' '}
                    • Work Session:{' '}
                    <strong className="text-slate-900 dark:text-white">
                      {formatMetric(liveSummary?.work_session_duration_hours, 1)} h/day
                    </strong>{' '}
                    • Tasks: <strong className="text-slate-900 dark:text-white">{formatPct(liveSummary?.task_completion_rate)}</strong>
                  </>
                )}
              </p>
              <div className="mt-4 pt-4 border-t border-slate-100 dark:border-slate-800">
                <Link
                  to="/app/insights"
                  className="text-xs font-semibold text-indigo-600 dark:text-indigo-400 hover:underline inline-flex items-center"
                >
                  Inspect Telemetry Insights <ArrowRight className="w-3.5 h-3.5 ml-1" />
                </Link>
              </div>
            </div>

            {/* Card 2: Pattern Status / Baseline Comparison */}
            <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs">
              <div className="flex items-center justify-between text-slate-500 dark:text-slate-400 mb-3">
                <span className="text-xs font-semibold uppercase tracking-wider">Work Pattern Changes</span>
                <Activity className="w-4 h-4 text-cyan-500" />
              </div>
              {isExplicitDemo ? (
                <>
                  <p
                    className={`text-3xl font-extrabold ${activePersona.driftStatus.status === 'DRIFT_DETECTED'
                      ? 'text-amber-400'
                      : 'text-emerald-400'
                      }`}
                  >
                    {activePersona.driftStatus.status === 'DRIFT_DETECTED' ? 'Shift Detected' : 'Routine Stable'}
                  </p>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-2">
                    {activePersona.driftStatus.status === 'DRIFT_DETECTED'
                      ? activePersona.driftStatus.featureComparison?.[0]?.whatItMeans ||
                      'Noticeable shift observed in demo habits compared to baseline.'
                      : 'Demo work habits and focus schedules remain steady within baseline limits.'}
                  </p>
                </>
              ) : (
                <>
                  <p className={`text-3xl font-extrabold ${focusSignal.colorClass}`}>{focusSignal.label}</p>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-2">
                    {focusMetric && focusMetric.sample_count >= 2
                      ? `Focus ${formatBaselineDelta(focusMetric, insights, 'h')} across ${insights?.records_analyzed} observation(s) (${insights?.date_range?.start} to ${insights?.date_range?.end}).`
                      : `Insufficient samples (${insights?.records_analyzed ?? 0} observation(s)) to establish baseline variation.`}
                  </p>
                </>
              )}
              <div className="mt-4 pt-4 border-t border-slate-100 dark:border-slate-800">
                <Link
                  to="/app/drift"
                  className="text-xs font-semibold text-cyan-600 dark:text-cyan-400 hover:underline inline-flex items-center"
                >
                  View Pattern Changes <ArrowRight className="w-3.5 h-3.5 ml-1" />
                </Link>
              </div>
            </div>

            {/* Card 3: Sleep, Screen Exposure & Coverage (or Demo Tips) */}
            <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs">
              <div className="flex items-center justify-between text-slate-500 dark:text-slate-400 mb-3">
                <span className="text-xs font-semibold uppercase tracking-wider">
                  {isExplicitDemo ? 'Suggested Next Step' : 'Recovery & Screen Balance'}
                </span>
                <Sparkles className="w-4 h-4 text-purple-500" />
              </div>
              {isExplicitDemo ? (
                <>
                  <p className="text-3xl font-extrabold text-slate-900 dark:text-white">
                    {activePersona.recommendations.length} Actionable Tips
                  </p>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-2">
                    {activePersona.recommendations[0]?.title ||
                      'Prioritized demo tips to protect deep work.'}
                  </p>
                </>
              ) : (
                <>
                  <p className="text-3xl font-extrabold text-slate-900 dark:text-white">
                    {formatMetric(liveSummary?.sleep_hours, 1)}{' '}
                    <span className="text-base font-semibold text-slate-400">h/night</span>
                  </p>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-2">
                    Screen Time:{' '}
                    <strong className="text-slate-900 dark:text-white">
                      {formatMetric(liveSummary?.screen_time_hours, 1)} h/day
                    </strong>{' '}
                    • Coverage:{' '}
                    <strong className="text-slate-900 dark:text-white">
                      {formatPct(insights?.data_completeness)}
                    </strong>{' '}
                    ({timeRange})
                  </p>
                </>
              )}
              <div className="mt-4 pt-4 border-t border-slate-100 dark:border-slate-800">
                <Link
                  to="/app/recommendations"
                  className="text-xs font-semibold text-purple-600 dark:text-purple-400 hover:underline inline-flex items-center"
                >
                  Explore Recommendations <ArrowRight className="w-3.5 h-3.5 ml-1" />
                </Link>
              </div>
            </div>
          </div>

          {/* Prominent Trend Visualization & Time-Range Selector */}
          <div className="rounded-2xl bg-slate-900 border border-slate-800 p-6 shadow-sm">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6">
              <div>
                <h2 className="text-base font-bold text-white flex items-center gap-2">
                  <Activity className="w-5 h-5 text-indigo-400" />
                  Personal Behavioural Trends & Focus Telemetry
                  {telemetryRefreshing && (
                    <span className="text-[11px] font-normal text-indigo-300">(Updating...)</span>
                  )}
                </h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  {isExplicitDemo
                    ? 'Synthetic daily deep work focus hours versus meeting exposure over the selected observation window.'
                    : `Daily focus duration vs work session duration (${insights?.date_range?.start} to ${insights?.date_range?.end}, ${insights?.records_analyzed} observation(s)).`}
                </p>
              </div>

              <div className="flex items-center space-x-1.5 p-1 bg-slate-950 border border-slate-800 rounded-xl text-xs">
                {(['7D', '14D', '30D', '90D'] as const).map((range) => (
                  <button
                    key={range}
                    type="button"
                    onClick={() => setTimeRange(range)}
                    className={`px-3 py-1 rounded-lg font-medium transition ${timeRange === range
                      ? 'bg-indigo-600 text-white shadow-sm'
                      : 'text-slate-400 hover:text-white hover:bg-slate-800'
                      }`}
                  >
                    {range}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
              {/* Main Bar Chart */}
              <div className="lg:col-span-2 h-72">
                <div className="h-full flex flex-col">
                  <div className="flex items-center justify-between text-xs text-slate-400 mb-2">
                    <div className="flex items-center space-x-4">
                      <span className="flex items-center space-x-1.5">
                        <span className="w-2.5 h-2.5 rounded-full bg-indigo-500" />
                        <span>Focus Hours (hrs/day)</span>
                      </span>
                      <span className="flex items-center space-x-1.5">
                        <span className="w-2.5 h-2.5 rounded-full bg-cyan-400" />
                        <span>{isExplicitDemo ? 'Meeting Duration (hrs/day)' : 'Work Session (hrs/day)'}</span>
                      </span>
                    </div>
                    <span className="text-[11px] text-slate-500">Unit: Hours / Day</span>
                  </div>

                  <div className="flex-1 bg-slate-950/80 border border-slate-800/80 rounded-xl p-4 flex flex-col justify-between overflow-hidden">
                    <div className="flex items-end gap-1.5 h-44">
                      {(isExplicitDemo ? demoSeries : liveSeries).map((item, i) => {
                        const focusVal = isExplicitDemo
                          ? (item as (typeof demoSeries)[number]).focusHours
                          : (item as (typeof liveSeries)[number]).focus_duration_hours;
                        const secondaryVal = isExplicitDemo
                          ? (item as (typeof demoSeries)[number]).meetingHours
                          : (item as (typeof liveSeries)[number]).work_session_duration_hours;
                        const dateLabel = isExplicitDemo
                          ? (item as (typeof demoSeries)[number]).dayOfWeek.slice(0, 3)
                          : (item as (typeof liveSeries)[number]).record_date.slice(5);
                        const totalBars = (isExplicitDemo ? demoSeries : liveSeries).length;
                        const showLabel =
                          totalBars <= 14 ||
                          i === 0 ||
                          i === totalBars - 1 ||
                          i % Math.ceil(totalBars / 7) === 0;

                        return (
                          <div key={i} className="flex-1 min-w-0 flex flex-col items-center h-full justify-end group">
                            <div className="w-full flex space-x-0.5 items-end justify-center h-36">
                              <div
                                style={{ height: `${Math.min(100, (focusVal / maxBarHours) * 100)}%` }}
                                className="flex-1 max-w-3.5 bg-indigo-500/80 hover:bg-indigo-400 rounded-t transition-all"
                                title={`Focus: ${focusVal.toFixed(1)}h`}
                              />
                              <div
                                style={{ height: `${Math.min(100, (secondaryVal / maxBarHours) * 100)}%` }}
                                className="flex-1 max-w-3.5 bg-cyan-400/80 hover:bg-cyan-300 rounded-t transition-all"
                                title={`${isExplicitDemo ? 'Meeting' : 'Work Session'}: ${secondaryVal.toFixed(1)}h`}
                              />
                            </div>
                            <span className="text-[10px] text-slate-400 mt-2 font-mono h-3.5">
                              {showLabel ? dateLabel : ''}
                            </span>
                          </div>
                        );
                      })}
                    </div>

                    <div className="pt-2 border-t border-slate-800/80 flex items-center justify-between text-[11px] text-slate-400">
                      {isExplicitDemo ? (
                        <>
                          <span>
                            Average Focus:{' '}
                            <strong className="text-indigo-300">
                              {activePersona.baseline.meanFocusHours.toFixed(1)}h
                            </strong>{' '}
                            (Demo Baseline)
                          </span>
                          <span>
                            Meeting Density:{' '}
                            <strong className="text-cyan-300">
                              {activePersona.baseline.meanMeetingHours.toFixed(1)}h
                            </strong>{' '}
                            (Demo Fixture)
                          </span>
                        </>
                      ) : (
                        <>
                          <span>
                            Average Focus ({timeRange}):{' '}
                            <strong className="text-indigo-300">
                              {formatMetric(liveSummary?.focus_duration_hours, 1)}h
                            </strong>
                          </span>
                          <span>
                            Work Session ({timeRange}):{' '}
                            <strong className="text-cyan-300">
                              {formatMetric(liveSummary?.work_session_duration_hours, 1)}h
                            </strong>{' '}
                            ({formatPct(liveSummary?.work_session_utilization)} util.)
                          </span>
                        </>
                      )}
                    </div>
                  </div>
                </div>
              </div>

              {/* Right Summary Cards: Real Period & Baseline Comparisons */}
              <div className="space-y-3 flex flex-col justify-between">
                {isExplicitDemo ? (
                  <>
                    <div className="p-4 bg-slate-950 border border-slate-800 rounded-xl">
                      <div className="flex items-center justify-between text-xs text-slate-400 mb-1">
                        <span>Demo Consistency Index</span>
                        <span className="text-cyan-400 font-semibold">Demo Fixture</span>
                      </div>
                      <div className="text-xl font-bold text-white">
                        {activePersona.baseline.stabilityIndex.toFixed(0)} / 100
                      </div>
                      <p className="text-[11px] text-slate-400 mt-1">
                        Synthetic persona scenario: {activePersona.name}.
                      </p>
                    </div>
                    <div className="p-4 bg-slate-950 border border-slate-800 rounded-xl">
                      <div className="flex items-center justify-between text-xs text-slate-400 mb-1">
                        <span>Demo Interruptions</span>
                        <span className="text-amber-400 font-semibold">Demo Fixture</span>
                      </div>
                      <div className="text-xl font-bold text-white">
                        {activePersona.baseline.meanInterruptions.toFixed(1)} / day
                      </div>
                      <p className="text-[11px] text-slate-400 mt-1">
                        Calibrated from synthetic 90-day evaluation profile.
                      </p>
                    </div>
                    <div className="p-4 bg-slate-950 border border-slate-800 rounded-xl">
                      <div className="flex items-center justify-between text-xs text-slate-400 mb-1">
                        <span>Demo Productivity Score</span>
                        <span className="text-indigo-400 font-semibold">Demo Fixture</span>
                      </div>
                      <div className="text-xl font-bold text-indigo-400">
                        {activePersona.baseline.meanProductivityScore.toFixed(1)} / 100
                      </div>
                      <p className="text-[11px] text-slate-400 mt-1">
                        Synthetic evaluation baseline without live account data.
                      </p>
                    </div>
                  </>
                ) : (
                  <>
                    <div className="p-4 bg-slate-950 border border-slate-800 rounded-xl">
                      <div className="flex items-center justify-between text-xs text-slate-400 mb-1">
                        <span>Average Productivity Score</span>
                        <span className="text-indigo-300 font-semibold">
                          {formatBaselineDelta(prodMetric, insights, ' pts')}
                        </span>
                      </div>
                      <div className="text-xl font-bold text-indigo-400">
                        {formatMetric(liveSummary?.productivity_score, 1)} / 100
                      </div>
                      <p className="text-[11px] text-slate-400 mt-1">
                        30D Baseline: {formatMetric(prodMetric?.baseline_mean, 1)} • Std Dev:{' '}
                        {prodMetric?.observed_std !== null && prodMetric?.observed_std !== undefined
                          ? `±${prodMetric.observed_std.toFixed(2)}`
                          : 'N/A (n<2)'}
                      </p>
                    </div>

                    <div className="p-4 bg-slate-950 border border-slate-800 rounded-xl">
                      <div className="flex items-center justify-between text-xs text-slate-400 mb-1">
                        <span>Interruptions & Utilization</span>
                        <span className="text-amber-400 font-semibold">
                          {formatBaselineDelta(interrMetric, insights, '/day')}
                        </span>
                      </div>
                      <div className="text-xl font-bold text-white">
                        {formatMetric(liveSummary?.interruption_count, 1)} / day
                      </div>
                      <p className="text-[11px] text-slate-400 mt-1">
                        Work session utilization: {formatPct(liveSummary?.work_session_utilization)} • Focus std:{' '}
                        {focusMetric?.observed_std !== null && focusMetric?.observed_std !== undefined
                          ? `±${focusMetric.observed_std.toFixed(2)}h`
                          : 'N/A (n<2)'}
                      </p>
                    </div>

                    <div className="p-4 bg-slate-950 border border-slate-800 rounded-xl">
                      <div className="flex items-center justify-between text-xs text-slate-400 mb-1">
                        <span>Sleep, Screen & Completion</span>
                        <span className="text-emerald-400 font-mono text-[11px]">
                          {insights?.data_source}
                        </span>
                      </div>
                      <div className="text-xl font-bold text-white">
                        {formatPct(liveSummary?.task_completion_rate)} tasks
                      </div>
                      <p className="text-[11px] text-slate-400 mt-1">
                        Sleep: {formatMetric(liveSummary?.sleep_hours, 1)}h • Screen:{' '}
                        {formatMetric(liveSummary?.screen_time_hours, 1)}h • Observational non-clinical telemetry.
                      </p>
                    </div>
                  </>
                )}
              </div>
            </div>
          </div>
        </>
      )}

      {/* Recent Personal Activity */}
      <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs">
        <div className="flex items-center justify-between mb-4">
          <div>
            <h3 className="text-base font-bold text-slate-900 dark:text-white">
              Recent Personal Twin Inquiries
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Only inquiries initiated by your account are displayed.
            </p>
          </div>
          <Link
            to="/app/history"
            className="text-xs font-semibold text-indigo-600 dark:text-indigo-400 hover:underline"
          >
            View Full History →
          </Link>
        </div>

        {historyError && (
          <div className="mb-3 rounded-xl bg-amber-500/10 border border-amber-500/20 p-3 text-amber-300 text-xs flex items-center justify-between">
            <span>{historyError}</span>
            <button onClick={() => void loadPersonalData()} className="font-semibold underline ml-3">
              Retry
            </button>
          </div>
        )}

        {recentRuns.length === 0 ? (
          <div className="text-center py-10 px-4 rounded-xl border border-dashed border-slate-300 dark:border-slate-800">
            <BrainCircuit className="w-8 h-8 text-slate-400 mx-auto mb-2" />
            <p className="text-sm font-semibold text-slate-700 dark:text-slate-300">
              No inquiries yet
            </p>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-1 max-w-sm mx-auto">
              Ask your cognitive twin a question in the Agent Workspace or trigger an initial baseline analysis above.
            </p>
            <Link
              to="/app/agent"
              className="mt-4 inline-flex items-center px-3.5 py-2 text-xs font-semibold text-white bg-indigo-600 rounded-lg hover:bg-indigo-500 transition"
            >
              Open Agent Workspace
            </Link>
          </div>
        ) : (
          <div className="divide-y divide-slate-100 dark:divide-slate-800">
            {recentRuns.map((run) => (
              <div key={run.id} className="py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                <div className="flex items-start space-x-3">
                  <div className="w-7 h-7 rounded-lg bg-indigo-50 dark:bg-indigo-950/60 text-indigo-600 dark:text-indigo-400 flex items-center justify-center shrink-0 mt-0.5">
                    <Bot className="w-4 h-4" />
                  </div>
                  <div>
                    <p className="text-xs font-semibold text-slate-900 dark:text-slate-100 line-clamp-1">
                      {run.user_goal}
                    </p>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400 flex items-center space-x-2 mt-0.5">
                      <span>{new Date(run.created_at).toLocaleString()}</span>
                      <span>•</span>
                      <span>
                        Latency:{' '}
                        {typeof run.execution_latency === 'number'
                          ? `${run.execution_latency.toFixed(2)}s`
                          : 'N/A'}
                      </span>
                    </p>
                  </div>
                </div>

                <div className="flex items-center space-x-2 shrink-0">
                  <span
                    className={`px-2 py-0.5 rounded text-[10px] font-semibold uppercase ${run.status === 'COMPLETED'
                      ? 'bg-emerald-100 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-400'
                      : 'bg-amber-100 dark:bg-amber-950/60 text-amber-700 dark:text-amber-400'
                      }`}
                  >
                    {run.status}
                  </span>
                  <Link
                    to="/app/history"
                    className="text-xs text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
                  >
                    Details →
                  </Link>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
