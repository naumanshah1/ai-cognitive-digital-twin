import React, { useState, useEffect, useCallback, useMemo } from 'react';
import {
  Sparkles,
  RefreshCw,
  Filter,
  Layers,
  ShieldCheck,
  Bookmark,
  BookmarkCheck,
  BarChart2,
  HelpCircle,
  Info,
  CheckCircle2,
  ClipboardList,
} from 'lucide-react';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Cell,
} from 'recharts';
import { useAuth } from '../context/AuthContext';
import { useDemo } from '../context/DemoContext';
import { apiClient, ApiClientError } from '../services/api';
import type {
  TelemetryRecommendationItem,
  TelemetryRecommendationsResponse,
} from '../types/api';
import { LoadingSpinner } from '../components/common/LoadingSpinner';
import { ErrorAlert } from '../components/common/ErrorAlert';
import { EmptyState } from '../components/common/EmptyState';

const CATEGORY_META: Record<string, { label: string; short: string; color: string }> = {
  interruption_management: { label: 'Interruption Management', short: 'Interruptions', color: '#f59e0b' },
  session_pacing: { label: 'Session Pacing', short: 'Pacing', color: '#06b6d4' },
  focus_optimization: { label: 'Focus Optimization', short: 'Focus', color: '#6366f1' },
  sleep_recovery: { label: 'Sleep & Recovery', short: 'Sleep', color: '#8b5cf6' },
  stress_pacing: { label: 'Stress Pacing', short: 'Stress', color: '#ec4899' },
  task_calibration: { label: 'Task Calibration', short: 'Tasks', color: '#10b981' },
  data_collection: { label: 'Data Collection', short: 'Logging', color: '#64748b' },
  // Explicit Demo categories (used only when isExplicitDemo === true)
  FOCUS_ARCHITECTURE: { label: 'Focus Architecture', short: 'Focus', color: '#6366f1' },
  MEETING_HYGIENE: { label: 'Meeting Hygiene', short: 'Meetings', color: '#06b6d4' },
  RECOVERY_SLEEP: { label: 'Recovery & Sleep', short: 'Recovery', color: '#8b5cf6' },
  DIGITAL_WELLBEING: { label: 'Digital Wellbeing', short: 'Digital', color: '#10b981' },
};

const formatCategoryName = (cat: string): string => {
  return CATEGORY_META[cat]?.label || cat.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
};

const formatEvidenceKey = (key: string): string => {
  return key.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
};

const formatEvidenceValue = (val: unknown): string => {
  if (val === null || val === undefined) return 'N/A';
  if (typeof val === 'boolean') return val ? 'Yes' : 'No';
  if (typeof val === 'number') {
    if (!Number.isFinite(val)) return 'N/A';
    return Number.isInteger(val) ? String(val) : val.toFixed(2);
  }
  return String(val);
};

export const RecommendationsPage: React.FC = () => {
  const { user, loadingUser } = useAuth();
  const { isExplicitDemo, activePersona, setDemoMode } = useDemo();

  const [monitoringDays, setMonitoringDays] = useState<number>(7);
  const [categoryFilter, setCategoryFilter] = useState<string>('ALL');
  const [priorityFilter, setPriorityFilter] = useState<string>('ALL');
  const [savedRecommendations, setSavedRecommendations] = useState<Record<string, boolean>>({});
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [recReport, setRecReport] = useState<TelemetryRecommendationsResponse | null>(null);

  const loadRecommendations = useCallback(async () => {
    if (loadingUser) return;

    if (isExplicitDemo) {
      setError(null);
      setLoading(false);
      return;
    }

    if (!user) {
      setRecReport(null);
      setError('Authenticated user session is required to load personal recommendations.');
      setLoading(false);
      return;
    }

    setLoading(true);
    setError(null);

    try {
      const response = await apiClient.getTelemetryRecommendations({
        monitoring_days: monitoringDays,
      });
      setRecReport(response);
    } catch (err: unknown) {
      const msg =
        err instanceof ApiClientError
          ? err.message
          : err instanceof Error
          ? err.message
          : 'Unable to load behavioural recommendations.';
      setRecReport(null);
      setError(msg);
    } finally {
      setLoading(false);
    }
  }, [loadingUser, isExplicitDemo, user, monitoringDays]);

  useEffect(() => {
    setCategoryFilter('ALL');
    setPriorityFilter('ALL');
    void loadRecommendations();
  }, [user?.id, isExplicitDemo, monitoringDays, loadRecommendations]);

  const handleToggleSave = (recId: string) => {
    const scopeKey = `${isExplicitDemo ? activePersona.id : user?.id || 'anon'}:${recId}`;
    setSavedRecommendations((prev) => ({
      ...prev,
      [scopeKey]: !prev[scopeKey],
    }));
  };

  const isRecSaved = (recId: string): boolean => {
    const scopeKey = `${isExplicitDemo ? activePersona.id : user?.id || 'anon'}:${recId}`;
    return Boolean(savedRecommendations[scopeKey]);
  };

  const savedCountForCurrentScope = useMemo(() => {
    const prefix = `${isExplicitDemo ? activePersona.id : user?.id || 'anon'}:`;
    return Object.entries(savedRecommendations).filter(
      ([k, v]) => k.startsWith(prefix) && v,
    ).length;
  }, [savedRecommendations, isExplicitDemo, activePersona.id, user?.id]);

  // --- Live Mode lists & chart data ---
  const liveRecs = useMemo<TelemetryRecommendationItem[]>(() => {
    if (!recReport?.recommendations) return [];
    return [...recReport.recommendations].sort((a, b) => {
      if (b.priority_score !== a.priority_score) return b.priority_score - a.priority_score;
      return a.recommendation_id.localeCompare(b.recommendation_id);
    });
  }, [recReport]);

  const liveFilteredRecs = useMemo(() => {
    return liveRecs.filter((rec) => {
      const matchCat = categoryFilter === 'ALL' || rec.category === categoryFilter;
      const matchPri = priorityFilter === 'ALL' || rec.priority_label === priorityFilter;
      return matchCat && matchPri;
    });
  }, [liveRecs, categoryFilter, priorityFilter]);

  const liveCategoryFilters = useMemo(() => {
    const cats = Array.from(new Set(liveRecs.map((r) => r.category)));
    return [
      { id: 'ALL', label: 'All Domains' },
      ...cats.map((c) => ({ id: c, label: formatCategoryName(c) })),
    ];
  }, [liveRecs]);

  const liveCategoryChartData = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const r of liveRecs) {
      counts[r.category] = (counts[r.category] || 0) + 1;
    }
    return Object.entries(counts).map(([cat, count]) => ({
      name: CATEGORY_META[cat]?.short || formatCategoryName(cat),
      count,
      color: CATEGORY_META[cat]?.color || '#6366f1',
    }));
  }, [liveRecs]);

  const liveHighPriorityCount = useMemo(
    () => liveRecs.filter((r) => r.priority_label === 'HIGH').length,
    [liveRecs],
  );

  // --- Explicit Demo Mode lists & chart data ---
  const demoRecs = activePersona.recommendations;
  const demoFilteredRecs = useMemo(() => {
    return demoRecs.filter((rec) => {
      const matchCat = categoryFilter === 'ALL' || rec.category === categoryFilter;
      const matchPri = priorityFilter === 'ALL' || rec.priorityLabel === priorityFilter;
      return matchCat && matchPri;
    });
  }, [demoRecs, categoryFilter, priorityFilter]);

  const demoCategoryChartData = useMemo(() => {
    const counts: Record<string, number> = {
      FOCUS_ARCHITECTURE: 0,
      MEETING_HYGIENE: 0,
      RECOVERY_SLEEP: 0,
      DIGITAL_WELLBEING: 0,
    };
    demoRecs.forEach((r) => {
      if (counts[r.category] !== undefined) counts[r.category]++;
    });
    return Object.entries(counts).map(([cat, count]) => ({
      name: CATEGORY_META[cat]?.short || cat,
      count,
      color: CATEGORY_META[cat]?.color || '#6366f1',
    }));
  }, [demoRecs]);

  if (!isExplicitDemo && (loadingUser || (loading && !recReport && !error))) {
    return <LoadingSpinner message="Evaluating personal behavioural recommendations..." fullHeight />;
  }

  const liveHasData = Boolean(recReport?.has_data);
  const isLiveInsufficient = Boolean(recReport?.insufficient_data);

  return (
    <div className="space-y-8">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="inline-flex items-center space-x-2 px-3 py-1 rounded-full text-xs font-semibold bg-purple-500/10 text-purple-400 border border-purple-500/20 mb-2">
            <Sparkles className="w-3.5 h-3.5" />
            <span>
              {isExplicitDemo
                ? `Synthetic Demo Preview · ${activePersona.name}`
                : liveHasData
                ? `Evidence-Based Rule Engine · ${recReport?.data_source}`
                : 'Targeted Behavioural Suggestions · Awaiting Telemetry'}
            </span>
          </div>
          <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-slate-900 dark:text-white">
            Recommendations Action Centre
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1 max-w-3xl">
            Explainable, non-clinical adjustments synthesized directly from your persisted behavioural observations
            and longitudinal drift checks.
          </p>
        </div>

        {/* Provenance & Scope Context */}
        <div className="flex flex-wrap items-center gap-3">
          {isExplicitDemo && (
            <button
              type="button"
              onClick={() => setDemoMode(false)}
              className="px-3.5 py-2 rounded-xl text-xs font-semibold text-emerald-300 bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/30 transition"
            >
              Use Live Data
            </button>
          )}
          <div className="flex items-center space-x-2 px-3 py-2 rounded-xl bg-slate-100 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-xs">
            <Layers className="w-4 h-4 text-purple-500 shrink-0" />
            <div>
              <div className="font-semibold text-slate-700 dark:text-slate-300">
                {isExplicitDemo
                  ? `${activePersona.name} (Synthetic Demo)`
                  : user?.display_name || user?.username || 'Live Account Data'}
              </div>
              <div className="text-[11px] text-slate-400 font-mono">
                {isExplicitDemo
                  ? 'synthetic_demo_telemetry · Demo Mode'
                  : recReport?.monitoring_window
                  ? `${recReport.observations_in_window} obs (${recReport.monitoring_window.start} to ${recReport.monitoring_window.end})`
                  : `${recReport?.total_available_records ?? 0} total records`}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Live Error State */}
      {!isExplicitDemo && error && (
        <ErrorAlert
          title="Unable to Load Personal Recommendations"
          message={error}
          onRetry={() => void loadRecommendations()}
        />
      )}

      {/* Live Empty State */}
      {!isExplicitDemo && !error && recReport && !recReport.has_data && (
        <EmptyState
          title="No Persisted Behavioural Telemetry"
          description={
            recReport.limitations ||
            'No persisted behavioural observations are available for your account yet. Ingest daily observations to generate evidence-based recommendations.'
          }
          action={{
            label: 'Refresh Recommendations',
            onClick: () => void loadRecommendations(),
          }}
        />
      )}

      {/* EXPLICIT DEMO MODE VIEW */}
      {isExplicitDemo && (
        <>
          <div className="rounded-xl bg-cyan-500/10 border border-cyan-500/30 p-4 text-xs text-cyan-200 flex items-center justify-between gap-3">
            <div>
              <strong className="uppercase tracking-wider mr-2">Synthetic Demo Mode:</strong>
              Showing illustrative recommendations for <strong>{activePersona.name}</strong> ({activePersona.recommendations.length} fixture items). Real-user telemetry is not mixed into demo views.
            </div>
          </div>

          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <div className="p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-xs">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Demo Suggestions</div>
              <div className="mt-2 text-2xl font-bold text-slate-900 dark:text-white">{demoRecs.length}</div>
              <div className="mt-1 text-[11px] text-cyan-400">synthetic_demo_telemetry</div>
            </div>
            <div className="p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-xs">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">High Priority</div>
              <div className="mt-2 text-2xl font-bold text-rose-500">
                {demoRecs.filter((r) => r.priorityLabel === 'HIGH').length}
              </div>
              <div className="mt-1 text-[11px] text-slate-400">Demo Scenario</div>
            </div>
            <div className="p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-xs">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Saved in Demo</div>
              <div className="mt-2 text-2xl font-bold text-emerald-400">{savedCountForCurrentScope}</div>
            </div>
            <div className="p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-xs">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Data Source</div>
              <div className="mt-2 text-base font-bold text-cyan-300">Synthetic Fixture</div>
            </div>
          </div>

          <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs">
            <h2 className="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2 mb-3">
              <BarChart2 className="w-5 h-5 text-purple-500" />
              Demo Domain Breakdown
            </h2>
            <div className="h-44 w-full">
              <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                <BarChart data={demoCategoryChartData} layout="vertical" margin={{ top: 5, right: 30, left: 30, bottom: 5 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.2} horizontal={false} />
                  <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11, fill: '#64748b' }} />
                  <YAxis dataKey="name" type="category" tick={{ fontSize: 11, fill: '#64748b' }} width={70} />
                  <Tooltip />
                  <Bar dataKey="count" radius={[0, 4, 4, 0]} isAnimationActive={false}>
                    {demoCategoryChartData.map((entry, index) => (
                      <Cell key={`demo-cell-${index}`} fill={entry.color} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {demoFilteredRecs.map((rec) => (
              <div
                key={rec.id}
                className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs flex flex-col justify-between"
              >
                <div>
                  <div className="flex items-center justify-between gap-2 mb-3">
                    <div className="flex items-center space-x-2">
                      <span className="text-[10px] font-bold uppercase px-2.5 py-0.5 rounded-full bg-indigo-500/10 text-indigo-400 border border-indigo-500/20">
                        {rec.priorityLabel} PRIORITY (DEMO)
                      </span>
                      <span className="text-[11px] text-slate-400">{formatCategoryName(rec.category)}</span>
                    </div>
                  </div>
                  <h3 className="text-base font-bold text-slate-900 dark:text-white">{rec.title}</h3>
                  <div className="mt-3 p-3.5 rounded-xl bg-purple-50/50 dark:bg-purple-950/20 border border-purple-200/60 dark:border-purple-900/40 text-xs text-slate-800 dark:text-purple-200">
                    <strong>Demo Next Step:</strong> {rec.proposedAction}
                  </div>
                  <div className="mt-4 space-y-2 text-xs text-slate-600 dark:text-slate-400">
                    <div><strong>Rationale:</strong> {rec.rationale}</div>
                    <div><strong>Synthetic Fixture Evidence:</strong> {rec.evidence}</div>
                  </div>
                </div>
                <div className="mt-4 pt-3 border-t border-slate-100 dark:border-slate-800 flex justify-between text-[11px] text-slate-400 font-mono">
                  <span>synthetic_demo_telemetry</span>
                  <span>Priority Score: {(rec.priorityScore * 100).toFixed(0)}/100</span>
                </div>
              </div>
            ))}
          </div>
        </>
      )}

      {/* LIVE AUTHENTICATED TELEMETRY RECOMMENDATIONS */}
      {!isExplicitDemo && !error && recReport && liveHasData && (
        <>
          {/* Insufficient Historical Window Banner */}
          {isLiveInsufficient && (
            <div className="rounded-2xl bg-amber-950/20 border border-amber-500/30 p-5 text-xs text-amber-200 flex items-start gap-3">
              <Info className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
              <div className="space-y-1">
                <div className="text-sm font-bold text-white">
                  Insufficient Observation Coverage for Behavioural Rule Evaluation
                </div>
                <p className="leading-relaxed text-slate-300">
                  {recReport.limitations}
                </p>
              </div>
            </div>
          )}

          {/* KPI Ribbon */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <div className="p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-xs">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                Active Recommendations
              </div>
              <div className="mt-2 text-2xl font-bold text-slate-900 dark:text-white">
                {liveRecs.length}
              </div>
              <div className="mt-1 text-[11px] text-purple-400 font-mono">{recReport.data_source}</div>
            </div>

            <div className="p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-xs">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                High Priority Actions
              </div>
              <div className="mt-2 text-2xl font-bold text-rose-500">
                {liveHighPriorityCount}
              </div>
              <div className="mt-1 text-[11px] text-slate-400">Priority ≥ 70/100</div>
            </div>

            <div className="p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-xs">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                Saved to Plan
              </div>
              <div className="mt-2 text-2xl font-bold text-emerald-400">
                {savedCountForCurrentScope}
              </div>
              <div className="mt-1 text-[11px] text-emerald-500">
                Window Coverage: {(recReport.completeness_ratio * 100).toFixed(0)}%
              </div>
            </div>

            <div className="p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-xs">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                Model &amp; Scope Provenance
              </div>
              <div className="mt-2 text-sm font-bold text-slate-900 dark:text-white flex items-center gap-1.5">
                <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0" />
                <span className="truncate">{recReport.personalization_scope}</span>
              </div>
              <div className="mt-1 text-[11px] text-slate-400 font-mono">
                Training: {recReport.training_data_source}
              </div>
            </div>
          </div>

          {/* Domain Breakdown & Monitoring Window Controls */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <div className="lg:col-span-2 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs flex flex-col justify-between">
              <div>
                <h2 className="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2 mb-1">
                  <BarChart2 className="w-5 h-5 text-purple-500" />
                  Recommendation Domain Breakdown
                </h2>
                <p className="text-xs text-slate-500 dark:text-slate-400 mb-4">
                  Triggered heuristic categories across your recent {recReport.monitoring_window_days}-day window.
                </p>
              </div>

              {liveCategoryChartData.length === 0 ? (
                <div className="h-44 flex items-center justify-center text-xs text-slate-400 border border-dashed border-slate-800 rounded-xl p-4 text-center">
                  Zero behavioural friction rules triggered inside the current monitoring window.
                </div>
              ) : (
                <div className="h-44 w-full">
                  <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                    <BarChart data={liveCategoryChartData} layout="vertical" margin={{ top: 5, right: 30, left: 30, bottom: 5 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.2} horizontal={false} />
                      <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11, fill: '#64748b' }} />
                      <YAxis dataKey="name" type="category" tick={{ fontSize: 11, fill: '#64748b' }} width={85} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#0f172a',
                          border: '1px solid #334155',
                          borderRadius: '8px',
                          color: '#f8fafc',
                          fontSize: '12px',
                        }}
                        formatter={(val: unknown) => [`${val} Recommendation(s)`, 'Count']}
                      />
                      <Bar dataKey="count" radius={[0, 4, 4, 0]} isAnimationActive={false}>
                        {liveCategoryChartData.map((entry, index) => (
                          <Cell key={`cell-${index}`} fill={entry.color} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}

              <div className="mt-2 text-[11px] text-slate-400 pt-2 border-t border-slate-100 dark:border-slate-800 flex flex-wrap justify-between gap-2">
                <span>Rule-based heuristic &amp; Mann-Whitney U drift analysis (non-ML trained).</span>
                <span>Evaluated: {recReport.evaluation_date || 'N/A'}</span>
              </div>
            </div>

            {/* Monitoring Window & Refresh Controls */}
            <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs flex flex-col justify-between space-y-4">
              <div>
                <h2 className="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2 mb-1">
                  <ClipboardList className="w-5 h-5 text-indigo-400" />
                  Observation Window &amp; Re-evaluation
                </h2>
                <p className="text-xs text-slate-500 dark:text-slate-400 mb-3">
                  Evaluate rule triggers strictly against persisted observations.
                </p>

                <label htmlFor="monitoring-window-select" className="block text-xs font-medium text-slate-400 mb-1.5">
                  Monitoring Window:
                </label>
                <select
                  id="monitoring-window-select"
                  value={monitoringDays}
                  onChange={(e) => setMonitoringDays(Number(e.target.value))}
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-xs text-slate-900 dark:text-white"
                >
                  <option value={7}>Last 7 Days (Default)</option>
                  <option value={14}>Last 14 Days</option>
                  <option value={30}>Last 30 Days</option>
                </select>
              </div>

              <div className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed bg-slate-50 dark:bg-slate-950 p-3.5 rounded-xl border border-slate-200 dark:border-slate-800 space-y-1">
                <div>
                  <strong>Observations Evaluated:</strong> {recReport.observations_in_window} / {recReport.monitoring_window_days} days
                </div>
                <div>
                  <strong>Rules Checked:</strong> {recReport.rules_evaluated.length} ({recReport.rules_triggered.length} triggered)
                </div>
              </div>

              <button
                type="button"
                onClick={() => void loadRecommendations()}
                disabled={loading}
                className="w-full inline-flex items-center justify-center space-x-2 px-4 py-2.5 text-xs font-semibold rounded-xl text-white bg-purple-600 hover:bg-purple-500 shadow-md shadow-purple-600/30 transition disabled:opacity-50"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
                <span>{loading ? 'Refreshing Recommendations...' : 'Refresh Recommendations'}</span>
              </button>
            </div>
          </div>

          {/* Filter Toolbar (shown when recommendations exist) */}
          {liveRecs.length > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-4 p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-semibold text-slate-700 dark:text-slate-300 flex items-center gap-1.5 mr-2">
                  <Filter className="w-4 h-4 text-purple-500" />
                  Filter Domain:
                </span>
                {liveCategoryFilters.map((cat) => (
                  <button
                    key={cat.id}
                    type="button"
                    onClick={() => setCategoryFilter(cat.id)}
                    className={`px-3 py-1.5 rounded-lg font-medium transition ${
                      categoryFilter === cat.id
                        ? 'bg-purple-600 text-white shadow-xs'
                        : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700'
                    }`}
                  >
                    {cat.label}
                  </button>
                ))}
              </div>

              <div className="flex items-center space-x-2">
                <span className="text-slate-500 dark:text-slate-400">Priority:</span>
                <select
                  aria-label="Filter by priority"
                  value={priorityFilter}
                  onChange={(e) => setPriorityFilter(e.target.value)}
                  className="px-2.5 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                >
                  <option value="ALL">All Priorities</option>
                  <option value="HIGH">High Priority</option>
                  <option value="MODERATE">Moderate Priority</option>
                  <option value="NORMAL">Normal Priority</option>
                </select>
              </div>
            </div>
          )}

          {/* Balanced Routine (No Rules Triggered) OR Recommendation Cards Grid */}
          {liveRecs.length === 0 ? (
            <div className="rounded-2xl bg-emerald-950/15 border border-emerald-500/30 p-8 text-center space-y-2">
              <CheckCircle2 className="w-8 h-8 text-emerald-400 mx-auto" />
              <h3 className="text-base font-bold text-slate-900 dark:text-white">
                Balanced Routine — No Interventions Flagged
              </h3>
              <p className="text-xs text-slate-600 dark:text-slate-300 max-w-2xl mx-auto leading-relaxed">
                Evaluated {recReport.rules_evaluated.length} behavioural rules across {recReport.observations_in_window} persisted
                observations ({recReport.monitoring_window?.start} to {recReport.monitoring_window?.end}). No threshold
                or drift triggers exceeded limits.
              </p>
            </div>
          ) : liveFilteredRecs.length === 0 ? (
            <div className="p-12 text-center rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-slate-400 text-sm">
              No recommendations match the selected filters.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
              {liveFilteredRecs.map((rec) => {
                const isSaved = isRecSaved(rec.recommendation_id);
                const isHigh = rec.priority_label === 'HIGH';
                const evidenceEntries = Object.entries(rec.observed_evidence || {});

                return (
                  <div
                    key={rec.recommendation_id}
                    className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs flex flex-col justify-between hover:border-purple-500/40 transition"
                  >
                    <div>
                      {/* Card Header */}
                      <div className="flex items-center justify-between gap-2 mb-3">
                        <div className="flex flex-wrap items-center gap-2">
                          <span
                            className={`text-[10px] font-bold uppercase tracking-wider px-2.5 py-0.5 rounded-full ${
                              isHigh
                                ? 'bg-rose-500/10 text-rose-400 border border-rose-500/20'
                                : 'bg-indigo-500/10 text-indigo-400 border border-indigo-500/20'
                            }`}
                          >
                            {rec.priority_label} PRIORITY
                          </span>
                          <span className="text-[10px] font-semibold uppercase tracking-wider px-2 py-0.5 rounded-full bg-slate-800 text-slate-300 border border-slate-700">
                            Confidence: {rec.confidence}
                          </span>
                          <span className="text-[11px] text-slate-400 font-medium">
                            {formatCategoryName(rec.category)}
                          </span>
                        </div>

                        <button
                          type="button"
                          onClick={() => handleToggleSave(rec.recommendation_id)}
                          className={`p-1.5 rounded-lg transition ${
                            isSaved
                              ? 'text-purple-400 bg-purple-500/10'
                              : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800'
                          }`}
                          title={isSaved ? 'Remove from Plan' : 'Save to Action Plan'}
                        >
                          {isSaved ? (
                            <BookmarkCheck className="w-4 h-4 text-purple-400" />
                          ) : (
                            <Bookmark className="w-4 h-4" />
                          )}
                        </button>
                      </div>

                      <div className="text-[11px] font-mono text-slate-400 mb-1">
                        Rule ID: {rec.recommendation_id}
                      </div>
                      <h3 className="text-base font-bold text-slate-900 dark:text-white leading-snug">
                        {rec.title}
                      </h3>

                      {/* Distinct Section 1: General Guidance */}
                      <div className="mt-3 p-3.5 rounded-xl bg-purple-50/50 dark:bg-purple-950/20 border border-purple-200/60 dark:border-purple-900/40 text-xs text-slate-800 dark:text-purple-200 leading-relaxed space-y-1">
                        <div>
                          <strong className="text-purple-700 dark:text-purple-300">
                            Suggested Guidance (General Action):
                          </strong>{' '}
                          {rec.proposed_action}
                        </div>
                        <div className="text-[11px] text-slate-600 dark:text-purple-300/80">
                          <strong>Expected Direction:</strong> {rec.expected_direction}
                        </div>
                      </div>

                      {/* Distinct Section 2: Observed Personal Evidence */}
                      <div className="mt-4 p-3.5 rounded-xl bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 text-xs space-y-2">
                        <div className="font-semibold text-slate-800 dark:text-slate-200">
                          Observed Personal Evidence
                          {recReport.monitoring_window && (
                            <span className="ml-1.5 font-mono text-[11px] text-slate-400">
                              ({recReport.monitoring_window.start} to {recReport.monitoring_window.end})
                            </span>
                          )}
                        </div>
                        <p className="text-slate-600 dark:text-slate-300 leading-relaxed">{rec.explanation}</p>
                        {evidenceEntries.length > 0 && (
                          <div className="flex flex-wrap gap-2 pt-1">
                            {evidenceEntries.map(([key, val]) => (
                              <span
                                key={key}
                                className="px-2 py-1 rounded-md bg-slate-200/70 dark:bg-slate-900 border border-slate-300/60 dark:border-slate-800 text-[11px] font-mono text-slate-700 dark:text-slate-300"
                              >
                                {formatEvidenceKey(key)}: <strong>{formatEvidenceValue(val)}</strong>
                              </span>
                            ))}
                          </div>
                        )}
                      </div>

                      {/* Rationale & Limitations */}
                      <div className="mt-3 space-y-1.5 text-xs text-slate-600 dark:text-slate-400 leading-relaxed">
                        <div>
                          <strong className="text-slate-700 dark:text-slate-300">Rule Rationale:</strong>{' '}
                          {rec.rationale}
                        </div>
                        <div className="text-[11px] text-slate-500 dark:text-slate-400">
                          <strong>Limitation:</strong> {rec.limitations}
                        </div>
                      </div>
                    </div>

                    {/* Footer Priority & Non-Clinical Disclaimer */}
                    <div className="mt-5 pt-4 border-t border-slate-100 dark:border-slate-800 space-y-1.5">
                      <div className="flex items-center justify-between text-xs">
                        <span className="text-[11px] font-mono text-slate-400">
                          {recReport.data_source} · {recReport.personalization_scope}
                        </span>
                        <span className="text-[11px] text-slate-400 font-mono">
                          Priority Score: {(rec.priority_score * 100).toFixed(0)}/100
                        </span>
                      </div>
                      <p className="text-[11px] text-slate-500 dark:text-slate-400">{rec.disclaimer}</p>
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {/* Responsible AI & Provenance Disclosure */}
          <div className="rounded-2xl bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-800 p-5 text-xs text-slate-600 dark:text-slate-400 space-y-2">
            <div className="flex items-center space-x-2 font-semibold text-slate-800 dark:text-slate-200">
              <HelpCircle className="w-4 h-4 text-purple-500" />
              <span>Evidence Grounding, Provenance &amp; Limitations</span>
            </div>
            <p className="leading-relaxed">
              {recReport.methodology} Provenance: <code className="font-mono">{recReport.data_source}</code> · Model
              training: <code className="font-mono">{recReport.training_data_source}</code> · Personalization:{' '}
              <code className="font-mono">{recReport.personalization_scope}</code>.
            </p>
            <p className="leading-relaxed">
              <strong>Non-Clinical Notice:</strong> {recReport.disclaimer} {recReport.limitations}
            </p>
          </div>
        </>
      )}
    </div>
  );
};
