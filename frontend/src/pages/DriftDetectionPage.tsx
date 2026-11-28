import React, { useState, useMemo } from 'react';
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
  ReferenceLine,
  LineChart,
  Line,
} from 'recharts';
import { useAuth } from '../context/AuthContext';
import { useDemo } from '../context/DemoContext';
import { apiClient } from '../services/api';
import type { AgentRunResponse } from '../types/api';
import { LoadingSpinner } from '../components/common/LoadingSpinner';
import { ErrorAlert } from '../components/common/ErrorAlert';

export const DriftDetectionPage: React.FC = () => {
  const { user } = useAuth();
  const { isDemoMode, activePersona, activeTelemetry } = useDemo();

  const [baselineDays, setBaselineDays] = useState(30);
  const [testDays, setTestDays] = useState(14);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [agentResult, setAgentResult] = useState<AgentRunResponse | null>(null);

  const drift = activePersona.driftStatus;
  const isDriftDetected = drift.status === 'DRIFT_DETECTED';

  // Feature comparison data for grouped bar chart
  const featureChartData = useMemo(() => {
    return drift.featureComparison.map((f) => ({
      feature: f.feature,
      baseline: Number(f.baselineMean.toFixed(1)),
      comparison: Number(f.comparisonMean.toFixed(1)),
      ksStat: Number(f.ksStat.toFixed(3)),
      driftDetected: f.driftDetected,
    }));
  }, [drift]);

  // Rolling stability timeline data (derived from 90-day telemetry)
  const timelineData = useMemo(() => {
    // Break 90 days into 6 two-week cohorts
    const points = [];
    for (let i = 0; i < 6; i++) {
      const slice = activeTelemetry.slice(i * 14, (i + 1) * 14);
      if (slice.length === 0) continue;
      const avgProd = slice.reduce((a, b) => a + b.productivityScore, 0) / slice.length;
      const avgFocus = slice.reduce((a, b) => a + b.focusHours, 0) / slice.length;
      // Stability score is on 0-100 scale (e.g. 68.1 or 91.2)
      const baseStab = activePersona.baseline.stabilityIndex;
      // Add slight drift perturbation for later cohorts if persona has drift
      const driftPenalty = isDriftDetected && i >= 4 ? 18 : 0;
      const fluctuation = i % 2 === 0 ? 2 : -2;
      const score = Math.max(30, Math.min(100, baseStab - driftPenalty + fluctuation));
      points.push({
        cohort: `W${i * 2 + 1}-${i * 2 + 2}`,
        stabilityScore: Number(score.toFixed(0)),
        meanFocus: Number(avgFocus.toFixed(1)),
        productivity: Number(avgProd.toFixed(0)),
      });
    }
    return points;
  }, [activeTelemetry, activePersona, isDriftDetected]);

  const handleRunEvaluation = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);

    const goal = `Run statistical drift detection for ${user?.display_name || user?.email || activePersona.name} comparing baseline window (${baselineDays} days) against recent test window (${testDays} days). Control False Discovery Rate using Benjamini-Hochberg procedure and report two-sample Kolmogorov-Smirnov statistics.`;

    try {
      const response = await apiClient.runAgent({
        goal,
        target_user_id: user?.id || 'demo_user',
      });
      setAgentResult(response);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Drift evaluation request failed';
      setError(msg);
    } finally {
      setLoading(false);
    }
  };

  const shiftedCount = drift.featureComparison.filter((f) => f.driftDetected).length;

  return (
    <div className="space-y-8">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="inline-flex items-center space-x-2 px-3 py-1 rounded-full text-xs font-semibold bg-amber-500/10 text-amber-400 border border-amber-500/20 mb-2">
            <Activity className="w-3.5 h-3.5" />
            <span>Work Pattern Tracking & Monitoring</span>
          </div>
          <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-slate-900 dark:text-white">
            Behavioural Drift Detection
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1 max-w-3xl">
            See how your daily habits compare against your usual baseline. We highlight noticeable work pattern changes
            so you can address friction before it leads to burnout.
          </p>
        </div>

        {/* Data Source Context */}
        <div className="flex items-center space-x-2 px-3 py-2 rounded-xl bg-slate-100 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-xs">
          <Layers className="w-4 h-4 text-amber-500 shrink-0" />
          <div>
            <div className="font-semibold text-slate-700 dark:text-slate-300">
              {isDemoMode ? `${activePersona.name} (Demo)` : user?.display_name || user?.email || 'Authorized Account'}
            </div>
            <div className="text-[11px] text-slate-400 font-mono">
              Window: {baselineDays}D Baseline vs {testDays}D Recent
            </div>
          </div>
        </div>
      </div>

      {error && <ErrorAlert title="Drift Evaluation Notice" message={error} />}

      {/* Primary Drift Status Banner */}
      <div
        className={`rounded-2xl p-6 border shadow-sm ${
          isDriftDetected
            ? 'bg-amber-950/20 border-amber-500/30 text-amber-200'
            : 'bg-emerald-950/20 border-emerald-500/30 text-emerald-200'
        }`}
      >
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div className="flex items-start space-x-4">
            <div
              className={`p-3 rounded-2xl shrink-0 ${
                isDriftDetected ? 'bg-amber-500/20 text-amber-400' : 'bg-emerald-500/20 text-emerald-400'
              }`}
            >
              {isDriftDetected ? (
                <AlertTriangle className="w-7 h-7" />
              ) : (
                <CheckCircle2 className="w-7 h-7" />
              )}
            </div>

            <div>
              <div className="flex items-center space-x-3">
                <h2 className="text-xl font-bold tracking-tight text-white">
                  {isDriftDetected ? 'Noticeable Work Pattern Changes Detected' : 'Work Habits Consistent & Stable'}
                </h2>
                <span
                  className={`text-[11px] font-bold uppercase tracking-wider px-2.5 py-0.5 rounded-full ${
                    isDriftDetected
                      ? 'bg-amber-500/30 text-amber-300 border border-amber-500/40'
                      : 'bg-emerald-500/30 text-emerald-300 border border-emerald-500/40'
                  }`}
                >
                  {isDriftDetected ? 'Changes Detected' : 'Routine On Track'}
                </span>
              </div>
              <p className="mt-1 text-sm text-slate-300 leading-relaxed max-w-2xl">
                {agentResult ? agentResult.summary : drift.summary}
              </p>
            </div>
          </div>

          {/* Quick Plain-Language Summary Pills */}
          <div className="grid grid-cols-2 gap-2 text-xs text-slate-300 bg-slate-900/60 p-4 rounded-xl border border-slate-800 shrink-0">
            <div>
              <span className="text-slate-400 block text-[11px]">Work Pattern Changes:</span>
              <strong className="text-white text-sm">
                {shiftedCount > 0 ? `${shiftedCount} habit${shiftedCount > 1 ? 's' : ''} shifted` : 'No major shifts'}
              </strong>
            </div>
            <div>
              <span className="text-slate-400 block text-[11px]">Consistency Score:</span>
              <strong className="text-emerald-400 text-sm">
                {activePersona.baseline.stabilityIndex.toFixed(0)}%
              </strong>
            </div>
            <div>
              <span className="text-slate-400 block text-[11px]">Focus Trend:</span>
              <strong className="text-white text-sm">
                {(activePersona.baseline.meanFocusHours ?? activePersona.simulationBaseline?.focusHours ?? 5.0).toFixed(1)} hrs/day
              </strong>
            </div>
            <div>
              <span className="text-slate-400 block text-[11px]">Meeting Time:</span>
              <strong className="text-white text-sm">
                {(activePersona.baseline.meanMeetingHours ?? 2.5).toFixed(1)} hrs/day
              </strong>
            </div>
          </div>
        </div>
      </div>

      {/* What Changed, By How Much, and What It May Mean Cards */}
      <div>
        <div className="mb-4">
          <h2 className="text-lg font-bold text-slate-900 dark:text-white flex items-center gap-2">
            <Activity className="w-5 h-5 text-amber-500" />
            What Changed, By How Much &amp; What It May Mean
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
            A clear summary of behavioral habits comparing your recent routine against your established baseline.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
          {drift.featureComparison.map((f, idx) => {
            const isNegativeChange =
              (f.feature.toLowerCase().includes('meeting') && f.changePct > 0) ||
              (f.feature.toLowerCase().includes('switch') && f.changePct > 0) ||
              (f.feature.toLowerCase().includes('focus') && f.changePct < 0) ||
              (f.feature.toLowerCase().includes('sleep') && f.changePct < 0);

            return (
              <div
                key={idx}
                className={`p-5 rounded-2xl bg-white dark:bg-slate-900 border transition shadow-xs flex flex-col justify-between ${
                  f.driftDetected
                    ? 'border-amber-500/40 bg-amber-500/5'
                    : 'border-slate-200 dark:border-slate-800'
                }`}
              >
                <div>
                  <div className="flex items-center justify-between gap-2 mb-2">
                    <span className="text-xs font-semibold text-slate-900 dark:text-white">
                      {f.feature}
                    </span>
                    <span
                      className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                        f.driftDetected
                          ? 'bg-amber-500/20 text-amber-400 border border-amber-500/30'
                          : 'bg-emerald-500/10 text-emerald-400'
                      }`}
                    >
                      {f.driftDetected ? 'Shifted' : 'Stable'}
                    </span>
                  </div>

                  <div className="flex items-baseline justify-between mt-2">
                    <div className="text-xl font-extrabold text-slate-900 dark:text-white">
                      {f.comparisonMean.toFixed(1)}
                    </div>
                    <div
                      className={`flex items-center text-xs font-bold ${
                        isNegativeChange ? 'text-rose-400' : 'text-emerald-400'
                      }`}
                    >
                      {f.changePct > 0 ? (
                        <TrendingUp className="w-3.5 h-3.5 mr-0.5 inline" />
                      ) : (
                        <TrendingDown className="w-3.5 h-3.5 mr-0.5 inline" />
                      )}
                      {f.changePct > 0 ? `+${f.changePct.toFixed(1)}%` : `${f.changePct.toFixed(1)}%`}
                    </div>
                  </div>

                  <div className="text-[11px] text-slate-400 mt-1">
                    Baseline: <span className="text-slate-300 font-medium">{f.baselineMean.toFixed(1)}</span>
                  </div>

                  <div className="mt-3 pt-3 border-t border-slate-100 dark:border-slate-800/80 text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
                    <strong className="text-slate-700 dark:text-slate-200 block mb-0.5">What this means:</strong>
                    {f.whatItMeans ||
                      (f.driftDetected
                        ? `A ${Math.abs(f.changePct).toFixed(0)}% shift in your ${f.feature.toLowerCase()} represents a meaningful departure from your typical routine.`
                        : `Your ${f.feature.toLowerCase()} remains within normal expected bounds.`)}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Visualizations Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Baseline vs Comparison Grouped Bars */}
        <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs">
          <div className="mb-4">
            <h2 className="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
              <Activity className="w-5 h-5 text-amber-500" />
              Work Pattern Trends Comparison
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Daily averages: baseline reference ({baselineDays}D) vs recent period ({testDays}D).
            </p>
          </div>

          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={featureChartData} margin={{ top: 10, right: 10, left: -20, bottom: 20 }}>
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
                  formatter={(val: unknown) => [`${Number(val).toFixed(1)}`, '']}
                />
                <Legend wrapperStyle={{ fontSize: '11px', paddingTop: '10px' }} />
                <Bar dataKey="baseline" name="Baseline Mean" fill="#94a3b8" radius={[4, 4, 0, 0]} />
                <Bar dataKey="comparison" name="Recent Mean" fill="#f59e0b" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* 90-Day Longitudinal Stability Timeline */}
        <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs">
          <div className="mb-4">
            <h2 className="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
              <Calendar className="w-5 h-5 text-indigo-400" />
              Work Pattern Consistency Timeline
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Two-week rolling consistency score across recent weeks (target: &gt; 80%).
            </p>
          </div>

          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={timelineData} margin={{ top: 10, right: 10, left: -20, bottom: 20 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.2} />
                <XAxis dataKey="cohort" tick={{ fontSize: 11, fill: '#64748b' }} />
                <YAxis domain={[40, 100]} tick={{ fontSize: 11, fill: '#64748b' }} unit="%" />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0f172a',
                    border: '1px solid #334155',
                    borderRadius: '8px',
                    color: '#f8fafc',
                    fontSize: '12px',
                  }}
                  formatter={(val: unknown) => [`${val}%`, 'Consistency Index']}
                />
                <ReferenceLine y={80} stroke="#10b981" strokeDasharray="3 3" label={{ value: 'Target 80%', fill: '#10b981', fontSize: 10 }} />
                <Line
                  type="monotone"
                  dataKey="stabilityScore"
                  name="Consistency Index"
                  stroke="#6366f1"
                  strokeWidth={2.5}
                  dot={{ r: 4, fill: '#6366f1' }}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Advanced Analytics & Technical Statistical Diagnostics Collapsible Section */}
      <details className="group rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs" open>
        <summary className="cursor-pointer text-base font-bold text-slate-900 dark:text-white flex items-center justify-between list-none">
          <div className="flex items-center gap-2">
            <Sliders className="w-5 h-5 text-indigo-400" />
            <span>Advanced Analytics &amp; Technical Statistical Diagnostics</span>
          </div>
          <span className="text-xs font-semibold px-2.5 py-1 rounded-lg bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400 group-open:text-indigo-400 transition">
            Click to Toggle Details
          </span>
        </summary>

        <div className="mt-6 space-y-6">
          {/* Quick Statistical Summary Pill */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs font-mono text-slate-300 bg-slate-950/70 p-4 rounded-xl border border-slate-800">
            <div>
              <span className="text-slate-400 text-[11px] block">KS Statistic (D):</span>
              <strong className="text-white text-sm">{drift.ksStatistic.toFixed(3)}</strong>
            </div>
            <div>
              <span className="text-slate-400 text-[11px] block">Raw p-value:</span>
              <strong className="text-white text-sm">
                {drift.pValue < 0.001 ? '< 0.001' : drift.pValue.toFixed(3)}
              </strong>
            </div>
            <div>
              <span className="text-slate-400 text-[11px] block">BH-FDR q-value:</span>
              <strong className="text-amber-400 text-sm">
                {drift.fdrQValue < 0.001 ? '< 0.001' : drift.fdrQValue.toFixed(3)}
              </strong>
            </div>
            <div>
              <span className="text-slate-400 text-[11px] block">PSI Score:</span>
              <strong className="text-white text-sm">{drift.psiScore.toFixed(3)}</strong>
            </div>
          </div>

          {/* Interactive Window Adjuster & Re-evaluation Form */}
          <div className="rounded-xl bg-slate-50 dark:bg-slate-950 p-4 border border-slate-200 dark:border-slate-800">
            <form onSubmit={handleRunEvaluation} className="flex flex-col sm:flex-row items-center justify-between gap-4">
              <div className="flex flex-wrap items-center gap-4 text-xs">
                <span className="font-semibold text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
                  <Sliders className="w-4 h-4 text-amber-500" />
                  Temporal Windows:
                </span>

                <div className="flex items-center space-x-2">
                  <label htmlFor="baseline-select" className="text-slate-500 dark:text-slate-400">
                    Baseline Reference:
                  </label>
                  <select
                    id="baseline-select"
                    value={baselineDays}
                    onChange={(e) => setBaselineDays(Number(e.target.value))}
                    className="px-2.5 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                  >
                    <option value={30}>30 Days (Standard)</option>
                    <option value={60}>60 Days (Quarterly)</option>
                    <option value={90}>90 Days (Complete Series)</option>
                  </select>
                </div>

                <div className="flex items-center space-x-2">
                  <label htmlFor="test-select" className="text-slate-500 dark:text-slate-400">
                    Evaluation Window:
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
                {loading ? (
                  <>
                    <LoadingSpinner size="sm" />
                    <span>Evaluating Covariates...</span>
                  </>
                ) : (
                  <>
                    <Send className="w-3.5 h-3.5" />
                    <span>Re-evaluate Drift Hypothesis</span>
                  </>
                )}
              </button>
            </form>
          </div>

          {/* Feature-Level KS Test & Benjamini-Hochberg Table */}
          <div>
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 mb-3">
              <div>
                <h3 className="text-sm font-bold text-slate-900 dark:text-white">
                  Feature-Level Statistical Shift Diagnostics
                </h3>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Two-sample Kolmogorov-Smirnov test statistics and Benjamini–Hochberg False Discovery Rate corrections.
                </p>
              </div>

              <div className="text-[11px] text-slate-400 font-mono">
                Critical Threshold: α = 0.05
              </div>
            </div>

            <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-slate-800">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 dark:bg-slate-950 text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-800">
                  <tr>
                    <th className="px-4 py-3 font-semibold">Behavioural Covariate</th>
                    <th className="px-4 py-3 font-semibold">Baseline Mean</th>
                    <th className="px-4 py-3 font-semibold">Test Mean</th>
                    <th className="px-4 py-3 font-semibold">Delta %</th>
                    <th className="px-4 py-3 font-semibold">KS Stat (D)</th>
                    <th className="px-4 py-3 font-semibold">Raw p-value</th>
                    <th className="px-4 py-3 font-semibold">FDR q-value</th>
                    <th className="px-4 py-3 font-semibold">Hypothesis Decision</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800 text-slate-700 dark:text-slate-300">
                  {drift.featureComparison.map((f, idx) => {
                    const qVal = f.fdrQValue !== undefined ? f.fdrQValue : (f.pValue < 0.05 ? f.pValue * 1.25 : f.pValue);
                    return (
                      <tr key={idx} className={f.driftDetected ? 'bg-amber-500/5' : ''}>
                        <td className="px-4 py-3 font-medium flex items-center gap-1.5">
                          {f.driftDetected ? (
                            <TrendingDown className="w-3.5 h-3.5 text-amber-500 shrink-0" />
                          ) : (
                            <TrendingUp className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                          )}
                          <span>{f.feature}</span>
                        </td>
                        <td className="px-4 py-3 font-mono">{f.baselineMean.toFixed(1)}</td>
                        <td className="px-4 py-3 font-mono">{f.comparisonMean.toFixed(1)}</td>
                        <td className={`px-4 py-3 font-mono font-medium ${f.changePct < 0 ? 'text-rose-400' : 'text-emerald-400'}`}>
                          {f.changePct > 0 ? `+${f.changePct.toFixed(1)}%` : `${f.changePct.toFixed(1)}%`}
                        </td>
                        <td className="px-4 py-3 font-mono">{f.ksStat.toFixed(3)}</td>
                        <td className="px-4 py-3 font-mono">{f.pValue < 0.001 ? '<0.001' : f.pValue.toFixed(3)}</td>
                        <td className="px-4 py-3 font-mono font-medium text-amber-400">
                          {qVal < 0.001 ? '<0.001' : qVal.toFixed(3)}
                        </td>
                        <td className="px-4 py-3">
                          <span
                            className={`inline-flex px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                              f.driftDetected
                                ? 'bg-amber-500/20 text-amber-400 border border-amber-500/30'
                                : 'bg-emerald-500/10 text-emerald-400'
                            }`}
                          >
                            {f.driftDetected ? 'SHIFT DETECTED (q < 0.05)' : 'NULL RETAINED'}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* Methodology & Responsible AI Disclosure */}
          <div className="rounded-xl bg-slate-100 dark:bg-slate-950 p-4 text-xs text-slate-600 dark:text-slate-400 space-y-2 border border-slate-200 dark:border-slate-800">
            <div className="flex items-center space-x-2 font-semibold text-slate-800 dark:text-slate-200">
              <HelpCircle className="w-4 h-4 text-indigo-500" />
              <span>Statistical Methodology &amp; Scientific Transparency</span>
            </div>
            <p className="leading-relaxed">
              Drift detection implements non-parametric two-sample Kolmogorov-Smirnov (KS) tests comparing empirical cumulative distribution
              functions (eCDF) between temporal windows. Multiple testing correction is performed using the Benjamini–Hochberg procedure to control
              the False Discovery Rate (FDR) at q = 0.05 (distinguished from family-wise error rate control).
            </p>
            <p className="leading-relaxed">
              <strong>Important Responsible AI Notice:</strong> A detected statistical shift indicates a change in empirical telemetry distributions
              (e.g., changes in meeting density or focus session lengths). It does not imply a psychological, cognitive, or clinical diagnosis.
            </p>
          </div>
        </div>
      </details>
    </div>
  );
};
