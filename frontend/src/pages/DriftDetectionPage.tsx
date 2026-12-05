import React, { useState, useEffect, useCallback, useMemo } from 'react';
import {
  Activity,
  Send,
  AlertTriangle,
  CheckCircle2,
  Calendar,
  Layers,
  HelpCircle,
  TrendingDown,
  TrendingUp,
  Sliders,
  Info,
} from 'lucide-react';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  LineChart,
  Line,
} from 'recharts';
import { useAuth } from '../context/AuthContext';
import { useDemo } from '../context/DemoContext';
import { apiClient, ApiClientError } from '../services/api';
import type {
  TelemetryDriftFeatureItem,
  TelemetryDriftResponse,
} from '../types/api';
import { LoadingSpinner } from '../components/common/LoadingSpinner';
import { ErrorAlert } from '../components/common/ErrorAlert';
import { EmptyState } from '../components/common/EmptyState';

const formatNum = (val: number | null | undefined, digits: number = 2): string => {
  if (val === null || val === undefined || !Number.isFinite(val)) {
    return 'N/A';
  }
  return val.toFixed(digits);
};

const formatPValue = (val: number | null | undefined): string => {
  if (val === null || val === undefined || !Number.isFinite(val)) {
    return 'N/A';
  }
  if (val < 0.001) return '< 0.001';
  return val.toFixed(3);
};

const statusBadgeMeta = (status: string): { label: string; badgeClass: string } => {
  switch (status) {
    case 'strong_drift':
      return {
        label: 'Strong Drift',
        badgeClass: 'bg-amber-500/20 text-amber-300 border border-amber-500/40',
      };
    case 'tentative_drift':
      return {
        label: 'Tentative Drift',
        badgeClass: 'bg-amber-500/15 text-amber-400 border border-amber-500/30',
      };
    case 'no_drift':
      return {
        label: 'No Drift Detected',
        badgeClass: 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/30',
      };
    default:
      return {
        label: 'Insufficient Data',
        badgeClass: 'bg-slate-700/60 text-slate-300 border border-slate-600/50',
      };
  }
};

const FEATURE_PRIORITY: Record<string, number> = {
  strong_drift: 0,
  tentative_drift: 1,
  no_drift: 2,
  insufficient_data: 3,
};

export const DriftDetectionPage: React.FC = () => {
  const { user, loadingUser } = useAuth();
  const { isExplicitDemo, activePersona, activeTelemetry, setDemoMode } = useDemo();

  const [baselineDays, setBaselineDays] = useState(14);
  const [testDays, setTestDays] = useState(7);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [driftReport, setDriftReport] = useState<TelemetryDriftResponse | null>(null);

  const loadDriftReport = useCallback(async () => {
    if (loadingUser) return;

    if (isExplicitDemo) {
      setError(null);
      setLoading(false);
      return;
    }

    if (!user) {
      setDriftReport(null);
      setError('Authenticated user session is required to load personal drift analytics.');
      setLoading(false);
      return;
    }

    setLoading(true);
    setError(null);

    try {
      const report = await apiClient.getTelemetryDrift({
        reference_days: baselineDays,
        comparison_days: testDays,
      });
      setDriftReport(report);
    } catch (err: unknown) {
      const msg =
        err instanceof ApiClientError
          ? err.message
          : err instanceof Error
          ? err.message
          : 'Unable to load behavioural drift diagnostics.';
      setDriftReport(null);
      setError(msg);
    } finally {
      setLoading(false);
    }
  }, [loadingUser, isExplicitDemo, user, baselineDays, testDays]);

  useEffect(() => {
    void loadDriftReport();
  }, [user?.id, isExplicitDemo, baselineDays, testDays, loadDriftReport]);

  const handleRunEvaluation = async (e: React.FormEvent) => {
    e.preventDefault();
    await loadDriftReport();
  };

  // --- Derived live feature ordering & chart projections ---
  const sortedLiveFeatures = useMemo<TelemetryDriftFeatureItem[]>(() => {
    if (!driftReport?.feature_results) return [];
    return [...driftReport.feature_results].sort((a, b) => {
      const pa = FEATURE_PRIORITY[a.status] ?? 4;
      const pb = FEATURE_PRIORITY[b.status] ?? 4;
      if (pa !== pb) return pa - pb;
      return Math.abs(b.cohens_d ?? 0) - Math.abs(a.cohens_d ?? 0);
    });
  }, [driftReport]);

  const validStatisticalFeatures = useMemo(
    () => sortedLiveFeatures.filter((f) => f.status !== 'insufficient_data'),
    [sortedLiveFeatures],
  );

  const liveBarData = useMemo(() => {
    return sortedLiveFeatures
      .filter(
        (f) =>
          f.reference_summary?.mean !== null &&
          f.reference_summary?.mean !== undefined &&
          f.comparison_summary?.mean !== null &&
          f.comparison_summary?.mean !== undefined,
      )
      .slice(0, 8)
      .map((f) => ({
        feature: f.label,
        baseline: Number((f.reference_summary?.mean ?? 0).toFixed(2)),
        comparison: Number((f.comparison_summary?.mean ?? 0).toFixed(2)),
      }));
  }, [sortedLiveFeatures]);

  const liveAggregateStats = useMemo(() => {
    if (validStatisticalFeatures.length === 0) {
      return {
        maxAbsD: null as number | null,
        minRawP: null as number | null,
        minAdjQ: null as number | null,
        maxPsi: null as number | null,
      };
    }
    const ds = validStatisticalFeatures
      .map((f) => f.cohens_d)
      .filter((v): v is number => v !== null && v !== undefined && Number.isFinite(v))
      .map((v) => Math.abs(v));
    const raws = validStatisticalFeatures
      .map((f) => f.p_value_raw)
      .filter((v): v is number => v !== null && v !== undefined && Number.isFinite(v));
    const adjs = validStatisticalFeatures
      .map((f) => f.p_value_adjusted)
      .filter((v): v is number => v !== null && v !== undefined && Number.isFinite(v));
    const psis = validStatisticalFeatures
      .map((f) => f.psi)
      .filter((v): v is number => v !== null && v !== undefined && Number.isFinite(v));

    return {
      maxAbsD: ds.length > 0 ? Math.max(...ds) : null,
      minRawP: raws.length > 0 ? Math.min(...raws) : null,
      minAdjQ: adjs.length > 0 ? Math.min(...adjs) : null,
      maxPsi: psis.length > 0 ? Math.max(...psis) : null,
    };
  }, [validStatisticalFeatures]);

  // --- Explicit Demo Mode derived data (strictly isolated to isExplicitDemo) ---
  const demoDrift = activePersona.driftStatus;
  const demoDriftDetected = demoDrift.status === 'DRIFT_DETECTED';
  const demoBarData = useMemo(() => {
    return demoDrift.featureComparison.map((f) => ({
      feature: f.feature,
      baseline: Number(f.baselineMean.toFixed(1)),
      comparison: Number(f.comparisonMean.toFixed(1)),
    }));
  }, [demoDrift]);

  const demoTimelineData = useMemo(() => {
    const points = [];
    for (let i = 0; i < 6; i++) {
      const slice = activeTelemetry.slice(i * 14, (i + 1) * 14);
      if (slice.length === 0) continue;
      const avgProd = slice.reduce((a, b) => a + b.productivityScore, 0) / slice.length;
      const baseStab = activePersona.baseline.stabilityIndex;
      const driftPenalty = demoDriftDetected && i >= 4 ? 18 : 0;
      const fluctuation = i % 2 === 0 ? 2 : -2;
      const score = Math.max(30, Math.min(100, baseStab - driftPenalty + fluctuation));
      points.push({
        label: `W${i * 2 + 1}-${i * 2 + 2}`,
        avg_productivity_score: Number(avgProd.toFixed(1)),
        demo_stability_score: Number(score.toFixed(0)),
      });
    }
    return points;
  }, [activeTelemetry, activePersona, demoDriftDetected]);

  if (!isExplicitDemo && (loadingUser || (loading && !driftReport && !error))) {
    return <LoadingSpinner message="Evaluating longitudinal behavioural drift..." fullHeight />;
  }

  // Live banner state helpers
  const liveHasData = Boolean(driftReport?.has_data);
  const liveStatus = driftReport?.overall_status ?? 'insufficient_data';
  const isLiveInsufficient = liveStatus === 'insufficient_data';
  const isLiveStrong = liveStatus === 'strong_drift';
  const isLiveTentative = liveStatus === 'tentative_drift';
  const isLiveDetected = isLiveStrong || isLiveTentative;

  return (
    <div className="space-y-8">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="inline-flex items-center space-x-2 px-3 py-1 rounded-full text-xs font-semibold bg-amber-500/10 text-amber-400 border border-amber-500/20 mb-2">
            <Activity className="w-3.5 h-3.5" />
            <span>
              {isExplicitDemo
                ? `Synthetic Demo Preview · ${activePersona.name}`
                : liveHasData
                ? `Real-User Longitudinal Drift Analysis · ${driftReport?.data_source}`
                : 'Work Pattern Drift Monitoring · Awaiting Telemetry'}
            </span>
          </div>
          <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-slate-900 dark:text-white">
            Behavioural Drift Detection
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1 max-w-3xl">
            Compare your recent behavioural observations against your historical personal baseline to identify
            statistically supported shifts across work habits and recovery patterns.
          </p>
        </div>

        {/* Data Source Context & Provenance */}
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
            <Layers className="w-4 h-4 text-amber-500 shrink-0" />
            <div>
              <div className="font-semibold text-slate-700 dark:text-slate-300">
                {isExplicitDemo
                  ? `${activePersona.name} (Synthetic Demo)`
                  : user?.display_name || user?.username || 'Live Account Data'}
              </div>
              <div className="text-[11px] text-slate-400 font-mono">
                {isExplicitDemo
                  ? 'synthetic_demo_telemetry · Simulated Fixture'
                  : driftReport?.available_date_range
                  ? `${driftReport.total_available_records} records (${driftReport.available_date_range.start} to ${driftReport.available_date_range.end})`
                  : `Window: ${baselineDays}D Baseline vs ${testDays}D Recent`}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Live Error State (Zero synthetic fallback) */}
      {!isExplicitDemo && error && (
        <ErrorAlert
          title="Unable to Load Drift Analytics"
          message={error}
          onRetry={() => void loadDriftReport()}
        />
      )}

      {/* Live Empty Telemetry State */}
      {!isExplicitDemo && !error && driftReport && !driftReport.has_data && (
        <EmptyState
          title="No Persisted Behavioural Telemetry"
          description={
            driftReport.limitations ||
            'No persisted behavioural observations are stored for your account yet. Ingest daily observations before running longitudinal drift detection.'
          }
          action={{
            label: 'Refresh Drift Analysis',
            onClick: () => void loadDriftReport(),
          }}
        />
      )}

      {/* EXPLICIT DEMO MODE VIEW (Strictly separated) */}
      {isExplicitDemo && (
        <>
          <div
            className={`rounded-2xl p-6 border shadow-sm ${
              demoDriftDetected
                ? 'bg-amber-950/20 border-amber-500/30 text-amber-200'
                : 'bg-emerald-950/20 border-emerald-500/30 text-emerald-200'
            }`}
          >
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
              <div className="flex items-start space-x-4">
                <div
                  className={`p-3 rounded-2xl shrink-0 ${
                    demoDriftDetected ? 'bg-amber-500/20 text-amber-400' : 'bg-emerald-500/20 text-emerald-400'
                  }`}
                >
                  {demoDriftDetected ? <AlertTriangle className="w-7 h-7" /> : <CheckCircle2 className="w-7 h-7" />}
                </div>
                <div>
                  <div className="flex items-center space-x-3">
                    <h2 className="text-xl font-bold tracking-tight text-white">
                      {demoDriftDetected
                        ? 'Demo Scenario: Work Pattern Changes Detected'
                        : 'Demo Scenario: Habits Consistent & Stable'}
                    </h2>
                    <span className="text-[11px] font-bold uppercase tracking-wider px-2.5 py-0.5 rounded-full bg-cyan-500/20 text-cyan-300 border border-cyan-500/30">
                      Synthetic Demo Mode
                    </span>
                  </div>
                  <p className="mt-1 text-sm text-slate-300 leading-relaxed max-w-2xl">
                    {demoDrift.summary}
                  </p>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2 text-xs text-slate-300 bg-slate-900/60 p-4 rounded-xl border border-slate-800 shrink-0">
                <div>
                  <span className="text-slate-400 block text-[11px]">Shifted Demo Habits:</span>
                  <strong className="text-white text-sm">
                    {demoDrift.flaggedFeaturesCount} flagged
                  </strong>
                </div>
                <div>
                  <span className="text-slate-400 block text-[11px]">Demo Consistency:</span>
                  <strong className="text-emerald-400 text-sm">
                    {activePersona.baseline.stabilityIndex.toFixed(0)}%
                  </strong>
                </div>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
            {demoDrift.featureComparison.map((f, idx) => (
              <div
                key={idx}
                className={`p-5 rounded-2xl bg-white dark:bg-slate-900 border shadow-xs flex flex-col justify-between ${
                  f.driftDetected
                    ? 'border-amber-500/40 bg-amber-500/5'
                    : 'border-slate-200 dark:border-slate-800'
                }`}
              >
                <div>
                  <div className="flex items-center justify-between gap-2 mb-2">
                    <span className="text-xs font-semibold text-slate-900 dark:text-white">{f.feature}</span>
                    <span
                      className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                        f.driftDetected
                          ? 'bg-amber-500/20 text-amber-400 border border-amber-500/30'
                          : 'bg-emerald-500/10 text-emerald-400'
                      }`}
                    >
                      {f.driftDetected ? 'Demo Shifted' : 'Demo Stable'}
                    </span>
                  </div>
                  <div className="flex items-baseline justify-between mt-2">
                    <div className="text-xl font-extrabold text-slate-900 dark:text-white">
                      {f.comparisonMean.toFixed(1)}
                    </div>
                    <div className="text-xs font-bold text-slate-400">
                      {f.changePct > 0 ? `+${f.changePct.toFixed(1)}%` : `${f.changePct.toFixed(1)}%`}
                    </div>
                  </div>
                  <div className="text-[11px] text-slate-400 mt-1">
                    Demo Baseline: <span className="text-slate-300 font-medium">{f.baselineMean.toFixed(1)}</span>
                  </div>
                </div>
              </div>
            ))}
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs">
              <h2 className="text-base font-bold text-slate-900 dark:text-white mb-4">
                Demo Habit Means (Baseline vs Recent)
              </h2>
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                  <BarChart data={demoBarData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.2} />
                    <XAxis dataKey="feature" tick={{ fontSize: 10, fill: '#64748b' }} />
                    <YAxis tick={{ fontSize: 11, fill: '#64748b' }} />
                    <Tooltip />
                    <Legend />
                    <Bar dataKey="baseline" name="Demo Baseline" fill="#94a3b8" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                    <Bar dataKey="comparison" name="Demo Recent" fill="#f59e0b" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs">
              <h2 className="text-base font-bold text-slate-900 dark:text-white mb-4">
                Demo Rolling Pattern Index
              </h2>
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                  <LineChart data={demoTimelineData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.2} />
                    <XAxis dataKey="label" tick={{ fontSize: 11, fill: '#64748b' }} />
                    <YAxis domain={[30, 100]} tick={{ fontSize: 11, fill: '#64748b' }} />
                    <Tooltip />
                    <Line
                      type="monotone"
                      dataKey="demo_stability_score"
                      name="Demo Pattern Index"
                      stroke="#6366f1"
                      strokeWidth={2.5}
                      isAnimationActive={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>
        </>
      )}

      {/* REAL-USER LIVE DRIFT REPORT */}
      {!isExplicitDemo && !error && driftReport && liveHasData && (
        <>
          {/* Primary Real-User Drift Status Banner */}
          <div
            className={`rounded-2xl p-6 border shadow-sm ${
              isLiveInsufficient
                ? 'bg-slate-900 border-slate-700 text-slate-200'
                : isLiveDetected
                ? 'bg-amber-950/20 border-amber-500/30 text-amber-200'
                : 'bg-emerald-950/20 border-emerald-500/30 text-emerald-200'
            }`}
          >
            <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
              <div className="flex items-start space-x-4">
                <div
                  className={`p-3 rounded-2xl shrink-0 ${
                    isLiveInsufficient
                      ? 'bg-slate-800 text-slate-300'
                      : isLiveDetected
                      ? 'bg-amber-500/20 text-amber-400'
                      : 'bg-emerald-500/20 text-emerald-400'
                  }`}
                >
                  {isLiveInsufficient ? (
                    <Info className="w-7 h-7" />
                  ) : isLiveDetected ? (
                    <AlertTriangle className="w-7 h-7" />
                  ) : (
                    <CheckCircle2 className="w-7 h-7" />
                  )}
                </div>

                <div>
                  <div className="flex flex-wrap items-center gap-3">
                    <h2 className="text-xl font-bold tracking-tight text-white">
                      {isLiveInsufficient
                        ? 'Insufficient Historical Data for Drift Comparison'
                        : isLiveStrong
                        ? 'Strong Work Pattern Drift Detected'
                        : isLiveTentative
                        ? 'Tentative Work Pattern Changes Observed'
                        : 'No Behavioural Drift Detected'}
                    </h2>
                    <span className={`text-[11px] font-bold uppercase tracking-wider px-2.5 py-0.5 rounded-full ${statusBadgeMeta(liveStatus).badgeClass}`}>
                      {statusBadgeMeta(liveStatus).label}
                    </span>
                  </div>
                  <p className="mt-1.5 text-sm text-slate-300 leading-relaxed max-w-3xl">
                    {driftReport.summary_narrative}
                  </p>
                  {driftReport.reference_window && driftReport.comparison_window && (
                    <p className="mt-2 text-xs text-slate-400 font-mono">
                      Reference: {driftReport.reference_window.start} to {driftReport.reference_window.end} (n={driftReport.reference_sample_count}) ·
                      Recent: {driftReport.comparison_window.start} to {driftReport.comparison_window.end} (n={driftReport.comparison_sample_count})
                    </p>
                  )}
                </div>
              </div>

              {/* Grounded Backend Summary Metrics */}
              <div className="grid grid-cols-2 gap-3 text-xs text-slate-300 bg-slate-950/70 p-4 rounded-xl border border-slate-800 shrink-0 min-w-[260px]">
                <div>
                  <span className="text-slate-400 block text-[11px]">Flagged Features</span>
                  <strong className="text-white text-sm">
                    {isLiveInsufficient
                      ? 'Pending Samples'
                      : `${driftReport.drifted_features_count} of ${driftReport.evaluated_features_count}`}
                  </strong>
                </div>
                <div>
                  <span className="text-slate-400 block text-[11px]">Window Samples</span>
                  <strong className="text-white text-sm">
                    {driftReport.reference_sample_count} Ref / {driftReport.comparison_sample_count} Rec
                  </strong>
                </div>
                <div>
                  <span className="text-slate-400 block text-[11px]">Lowest BH-FDR q</span>
                  <strong className="text-amber-400 text-sm">
                    {formatPValue(liveAggregateStats.minAdjQ)}
                  </strong>
                </div>
                <div>
                  <span className="text-slate-400 block text-[11px]">Evaluation Date</span>
                  <strong className="text-emerald-400 text-sm">
                    {driftReport.evaluation_date || 'N/A'}
                  </strong>
                </div>
              </div>
            </div>
          </div>

          {/* Insufficient Historical Guidance Card OR Affected Features Breakdown */}
          {isLiveInsufficient && (
            <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs">
              <h3 className="text-base font-bold text-slate-900 dark:text-white mb-2">
                Minimum Sample Requirements Not Yet Met
              </h3>
              <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
                Statistical drift detection requires at least{' '}
                <strong>{driftReport.methodology.min_reference_samples} non-null observations</strong> in the{' '}
                {driftReport.reference_window_days}-day reference window (currently {driftReport.reference_sample_count})
                and at least{' '}
                <strong>{driftReport.methodology.min_comparison_samples} non-null observations</strong> in the{' '}
                {driftReport.comparison_window_days}-day comparison window (currently {driftReport.comparison_sample_count}).
                Unlike a stable &ldquo;no drift&rdquo; classification, no hypothesis test p-values or effect sizes are fabricated while sample counts remain below threshold.
              </p>
            </div>
          )}

          {/* Feature Comparison Cards */}
          {sortedLiveFeatures.length > 0 && (
            <div>
              <div className="mb-4">
                <h2 className="text-lg font-bold text-slate-900 dark:text-white flex items-center gap-2">
                  <Activity className="w-5 h-5 text-amber-500" />
                  Observed Feature Comparisons &amp; Evidence
                </h2>
                <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                  Per-feature distributions comparing recent observations against your historical reference period.
                </p>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
                {sortedLiveFeatures.slice(0, 8).map((f) => {
                  const badge = statusBadgeMeta(f.status);
                  const hasMean =
                    f.comparison_summary?.mean !== null && f.comparison_summary?.mean !== undefined;
                  const hasRefMean =
                    f.reference_summary?.mean !== null && f.reference_summary?.mean !== undefined;
                  const deltaPct = f.change_pct;

                  return (
                    <div
                      key={f.feature}
                      className={`p-5 rounded-2xl bg-white dark:bg-slate-900 border transition shadow-xs flex flex-col justify-between ${
                        f.status === 'strong_drift' || f.status === 'tentative_drift'
                          ? 'border-amber-500/40 bg-amber-500/5'
                          : 'border-slate-200 dark:border-slate-800'
                      }`}
                    >
                      <div>
                        <div className="flex items-center justify-between gap-2 mb-2">
                          <span className="text-xs font-semibold text-slate-900 dark:text-white">
                            {f.label}
                          </span>
                          <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${badge.badgeClass}`}>
                            {badge.label}
                          </span>
                        </div>

                        <div className="flex items-baseline justify-between mt-2">
                          <div className="text-xl font-extrabold text-slate-900 dark:text-white">
                            {hasMean ? formatNum(f.comparison_summary?.mean, 2) : 'N/A'}
                          </div>
                          <div className="text-xs font-bold text-slate-400">
                            {deltaPct !== null && deltaPct !== undefined
                              ? `${deltaPct > 0 ? '+' : ''}${deltaPct.toFixed(1)}%`
                              : 'N/A'}
                          </div>
                        </div>

                        <div className="text-[11px] text-slate-400 mt-1">
                          Reference:{' '}
                          <span className="text-slate-300 font-medium">
                            {hasRefMean ? formatNum(f.reference_summary?.mean, 2) : 'N/A'}
                          </span>
                          {f.status !== 'insufficient_data' && (
                            <span className="ml-2 font-mono text-slate-400">
                              (d={formatNum(f.cohens_d, 2)}, q={formatPValue(f.p_value_adjusted)})
                            </span>
                          )}
                        </div>

                        <div className="mt-3 pt-3 border-t border-slate-100 dark:border-slate-800/80 text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
                          {f.rationale}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Visualizations Grid */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Reference vs Recent Feature Means */}
            <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs">
              <div className="mb-4">
                <h2 className="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
                  <Activity className="w-5 h-5 text-amber-500" />
                  Reference vs Recent Feature Means
                </h2>
                <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                  Observed means across the {baselineDays}D reference window and {testDays}D recent window.
                </p>
              </div>

              {liveBarData.length === 0 ? (
                <div className="h-64 flex items-center justify-center text-xs text-slate-400 border border-dashed border-slate-800 rounded-xl p-4 text-center">
                  Both historical reference and recent comparison observations are required to plot comparative feature means.
                </div>
              ) : (
                <div className="h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                    <BarChart data={liveBarData} margin={{ top: 10, right: 10, left: -20, bottom: 25 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.2} />
                      <XAxis
                        dataKey="feature"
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
                      />
                      <Legend wrapperStyle={{ fontSize: '11px', paddingTop: '10px' }} />
                      <Bar dataKey="baseline" name="Reference Mean" fill="#94a3b8" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                      <Bar dataKey="comparison" name="Recent Mean" fill="#f59e0b" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>

            {/* Empirical Longitudinal Timeline */}
            <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs">
              <div className="mb-4">
                <h2 className="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
                  <Calendar className="w-5 h-5 text-indigo-400" />
                  Longitudinal Telemetry Windows
                </h2>
                <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                  Empirical window means computed strictly from your persisted telemetry series.
                </p>
              </div>

              {driftReport.longitudinal_windows.length < 2 ? (
                <div className="h-64 flex items-center justify-center text-xs text-slate-400 border border-dashed border-slate-800 rounded-xl p-4 text-center">
                  At least two empirical observation windows are required to display longitudinal trends.
                </div>
              ) : (
                <div className="h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                    <LineChart data={driftReport.longitudinal_windows} margin={{ top: 10, right: 10, left: -20, bottom: 20 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.2} />
                      <XAxis dataKey="label" tick={{ fontSize: 10, fill: '#64748b' }} />
                      <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: '#64748b' }} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#0f172a',
                          border: '1px solid #334155',
                          borderRadius: '8px',
                          color: '#f8fafc',
                          fontSize: '12px',
                        }}
                      />
                      <Legend wrapperStyle={{ fontSize: '11px' }} />
                      <Line
                        type="monotone"
                        dataKey="avg_productivity_score"
                        name="Mean Productivity"
                        stroke="#6366f1"
                        strokeWidth={2.5}
                        dot={{ r: 4, fill: '#6366f1' }}
                        isAnimationActive={false}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>
          </div>

          {/* Advanced Analytics & Statistical Diagnostics */}
          <details className="group rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs" open>
            <summary className="cursor-pointer text-base font-bold text-slate-900 dark:text-white flex items-center justify-between list-none">
              <div className="flex items-center gap-2">
                <Sliders className="w-5 h-5 text-indigo-400" />
                <span>Advanced Analytics &amp; Statistical Diagnostics</span>
              </div>
              <span className="text-xs font-semibold px-2.5 py-1 rounded-lg bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400">
                Click to Toggle Details
              </span>
            </summary>

            <div className="mt-6 space-y-6">
              {/* Statistical Summary Pills */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs font-mono text-slate-300 bg-slate-950/70 p-4 rounded-xl border border-slate-800">
                <div>
                  <span className="text-slate-400 text-[11px] block">Peak |Cohen&apos;s d|:</span>
                  <strong className="text-white text-sm">{formatNum(liveAggregateStats.maxAbsD, 2)}</strong>
                </div>
                <div>
                  <span className="text-slate-400 text-[11px] block">Min MWU Raw p:</span>
                  <strong className="text-white text-sm">{formatPValue(liveAggregateStats.minRawP)}</strong>
                </div>
                <div>
                  <span className="text-slate-400 text-[11px] block">Min BH-FDR q:</span>
                  <strong className="text-amber-400 text-sm">{formatPValue(liveAggregateStats.minAdjQ)}</strong>
                </div>
                <div>
                  <span className="text-slate-400 text-[11px] block">Peak PSI Score:</span>
                  <strong className="text-white text-sm">{formatNum(liveAggregateStats.maxPsi, 3)}</strong>
                </div>
              </div>

              {/* Interactive Window Adjuster */}
              <div className="rounded-xl bg-slate-50 dark:bg-slate-950 p-4 border border-slate-200 dark:border-slate-800">
                <form onSubmit={handleRunEvaluation} className="flex flex-col sm:flex-row items-center justify-between gap-4">
                  <div className="flex flex-wrap items-center gap-4 text-xs">
                    <span className="font-semibold text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
                      <Sliders className="w-4 h-4 text-amber-500" />
                      Temporal Windows:
                    </span>

                    <div className="flex items-center space-x-2">
                      <label htmlFor="baseline-select" className="text-slate-500 dark:text-slate-400">
                        Reference Baseline:
                      </label>
                      <select
                        id="baseline-select"
                        value={baselineDays}
                        onChange={(e) => setBaselineDays(Number(e.target.value))}
                        className="px-2.5 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                      >
                        <option value={14}>14 Days (Standard)</option>
                        <option value={30}>30 Days (Monthly)</option>
                        <option value={60}>60 Days (Quarterly)</option>
                        <option value={90}>90 Days (Extended)</option>
                      </select>
                    </div>

                    <div className="flex items-center space-x-2">
                      <label htmlFor="test-select" className="text-slate-500 dark:text-slate-400">
                        Comparison Window:
                      </label>
                      <select
                        id="test-select"
                        value={testDays}
                        onChange={(e) => setTestDays(Number(e.target.value))}
                        className="px-2.5 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                      >
                        <option value={7}>7 Days (Weekly)</option>
                        <option value={14}>14 Days (Bi-weekly)</option>
                        <option value={30}>30 Days (Monthly)</option>
                      </select>
                    </div>
                  </div>

                  <button
                    type="submit"
                    disabled={loading}
                    className="w-full sm:w-auto inline-flex items-center justify-center space-x-2 px-4 py-2 text-xs font-semibold rounded-xl text-white bg-amber-600 hover:bg-amber-500 shadow-md shadow-amber-600/30 transition disabled:opacity-50"
                  >
                    <Send className="w-3.5 h-3.5" />
                    <span>{loading ? 'Evaluating Covariates...' : 'Re-evaluate Drift Hypothesis'}</span>
                  </button>
                </form>
              </div>

              {/* Feature-Level Mann-Whitney U & Benjamini-Hochberg Table */}
              <div>
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 mb-3">
                  <div>
                    <h3 className="text-sm font-bold text-slate-900 dark:text-white">
                      Feature-Level Statistical Shift Diagnostics
                    </h3>
                    <p className="text-xs text-slate-500 dark:text-slate-400">
                      {driftReport.methodology.hypothesis_test} with {driftReport.methodology.multiple_testing_correction},{' '}
                      {driftReport.methodology.effect_size_metric}, and {driftReport.methodology.divergence_metrics.join(' / ')}.
                    </p>
                  </div>

                  <div className="text-[11px] text-slate-400 font-mono">
                    Alpha: α = {driftReport.methodology.significance_alpha} · Moderate |d| ≥ {driftReport.methodology.moderate_effect_threshold}
                  </div>
                </div>

                <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-slate-800">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-50 dark:bg-slate-950 text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-800">
                      <tr>
                        <th className="px-4 py-3 font-semibold">Behavioural Feature</th>
                        <th className="px-4 py-3 font-semibold">Ref Mean (n)</th>
                        <th className="px-4 py-3 font-semibold">Rec Mean (n)</th>
                        <th className="px-4 py-3 font-semibold">Delta %</th>
                        <th className="px-4 py-3 font-semibold">Cohen&apos;s d</th>
                        <th className="px-4 py-3 font-semibold">PSI</th>
                        <th className="px-4 py-3 font-semibold">MWU p-value</th>
                        <th className="px-4 py-3 font-semibold">BH-FDR q</th>
                        <th className="px-4 py-3 font-semibold">Classification</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800 text-slate-700 dark:text-slate-300">
                      {sortedLiveFeatures.map((f) => {
                        const badge = statusBadgeMeta(f.status);
                        const refText = f.reference_summary
                          ? `${formatNum(f.reference_summary.mean, 2)} (${f.reference_summary.count})`
                          : 'N/A (0)';
                        const cmpText = f.comparison_summary
                          ? `${formatNum(f.comparison_summary.mean, 2)} (${f.comparison_summary.count})`
                          : 'N/A (0)';
                        return (
                          <tr
                            key={f.feature}
                            className={
                              f.status === 'strong_drift' || f.status === 'tentative_drift'
                                ? 'bg-amber-500/5'
                                : ''
                            }
                          >
                            <td className="px-4 py-3 font-medium flex items-center gap-1.5">
                              {f.direction === 'decrease' ? (
                                <TrendingDown className="w-3.5 h-3.5 text-amber-500 shrink-0" />
                              ) : (
                                <TrendingUp className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                              )}
                              <span>{f.label}</span>
                            </td>
                            <td className="px-4 py-3 font-mono">{refText}</td>
                            <td className="px-4 py-3 font-mono">{cmpText}</td>
                            <td className="px-4 py-3 font-mono">
                              {f.change_pct !== null && f.change_pct !== undefined
                                ? `${f.change_pct > 0 ? '+' : ''}${f.change_pct.toFixed(1)}%`
                                : 'N/A'}
                            </td>
                            <td className="px-4 py-3 font-mono">{formatNum(f.cohens_d, 2)}</td>
                            <td className="px-4 py-3 font-mono">{formatNum(f.psi, 3)}</td>
                            <td className="px-4 py-3 font-mono">{formatPValue(f.p_value_raw)}</td>
                            <td className="px-4 py-3 font-mono font-medium text-amber-400">
                              {formatPValue(f.p_value_adjusted)}
                            </td>
                            <td className="px-4 py-3">
                              <span className={`inline-flex px-2 py-0.5 rounded-full text-[10px] font-semibold ${badge.badgeClass}`}>
                                {badge.label}
                              </span>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Methodology & Non-Clinical Notice */}
              <div className="rounded-xl bg-slate-100 dark:bg-slate-950 p-4 text-xs text-slate-600 dark:text-slate-400 space-y-2 border border-slate-200 dark:border-slate-800">
                <div className="flex items-center space-x-2 font-semibold text-slate-800 dark:text-slate-200">
                  <HelpCircle className="w-4 h-4 text-indigo-500" />
                  <span>Statistical Methodology &amp; Scientific Transparency</span>
                </div>
                <p className="leading-relaxed">
                  Backend drift analytics apply two-sided <strong>Mann-Whitney U</strong> non-parametric tests per
                  feature with <strong>Benjamini-Hochberg False Discovery Rate (BH-FDR)</strong> step-up adjustment
                  at &alpha; = {driftReport.methodology.significance_alpha}, paired with <strong>Cohen&apos;s d</strong>{' '}
                  standardized effect size (|d| &ge; {driftReport.methodology.moderate_effect_threshold} moderate, &ge;{' '}
                  {driftReport.methodology.strong_effect_threshold} strong), <strong>Population Stability Index (PSI)</strong>,
                  and <strong>Wasserstein-1 distance</strong>. Minimum window thresholds are{' '}
                  {driftReport.methodology.min_reference_samples} reference samples and{' '}
                  {driftReport.methodology.min_comparison_samples} comparison samples.
                </p>
                <p className="leading-relaxed">
                  <strong>Non-Clinical Disclosure:</strong> {driftReport.limitations}
                </p>
              </div>
            </div>
          </details>
        </>
      )}
    </div>
  );
};
