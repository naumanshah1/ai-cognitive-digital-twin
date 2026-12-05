import React, { useEffect, useState } from 'react';
import { useAuth } from '../../context/AuthContext';
import { api, ApiClientError } from '../../services/api';
import type { AdminAnalyticsResponse } from '../../types/api';
import {
  TrendingUp,
  Cpu,
  Clock,
  CheckCircle2,
  AlertTriangle,
  RefreshCw,
  Layers,
  BarChart3,
  Sliders,
  GitBranch,
} from 'lucide-react';
import {
  LineChart,
  Line,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts';

const WINDOW_OPTIONS: Array<{ label: string; days?: number }> = [
  { label: 'All Time', days: undefined },
  { label: '7D', days: 7 },
  { label: '30D', days: 30 },
  { label: '90D', days: 90 },
];

export const AdminAnalyticsPage: React.FC = () => {
  const { token } = useAuth();
  const [data, setData] = useState<AdminAnalyticsResponse | null>(null);
  const [daysFilter, setDaysFilter] = useState<number | undefined>(undefined);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchAnalytics = async (days: number | undefined = daysFilter) => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getAdminAnalytics(
        token || undefined,
        days !== undefined ? { days } : undefined
      );
      setData(res);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setError(err.message);
      } else {
        setError('Failed to load operational model analytics.');
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchAnalytics(daysFilter);
  }, [token, daysFilter]);

  const toolEntries = Object.entries(data?.tool_usage || {});
  const toolData = toolEntries.map(([name, count]) => ({
    name: name.replace(/_/g, ' '),
    count,
  }));
  const providerEntries = Object.entries(data?.provider_distribution || {});
  const mlEval = data?.ml_evaluation;
  const regChartData = (mlEval?.regression?.candidates || [])
    .filter((c) => c.val_metrics)
    .map((c) => ({
      name: c.model_name.replace(' Regressor', '').replace(' (Mean Baseline)', ''),
      rmse: Number((c.val_metrics?.rmse ?? 0).toFixed(2)),
      mae: Number((c.val_metrics?.mae ?? 0).toFixed(2)),
    }));

  const formatMetric = (value: number | null | undefined, suffix: string) =>
    value !== null && value !== undefined ? `${value}${suffix}` : 'N/A';

  return (
    <div className="space-y-8">
      {/* Top Header */}
      <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white tracking-tight">Model & Engine Analytics</h1>
          <p className="text-slate-400 mt-1 text-sm">
            Operational performance, latency distributions, and tool execution frequencies across the cognitive engine.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg bg-slate-900 border border-slate-800 p-0.5">
            {WINDOW_OPTIONS.map((opt) => {
              const active = daysFilter === opt.days;
              return (
                <button
                  key={opt.label}
                  type="button"
                  onClick={() => setDaysFilter(opt.days)}
                  className={`px-2.5 py-1.5 text-xs font-medium rounded-md transition ${
                    active
                      ? 'bg-indigo-600 text-white'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
          <button
            type="button"
            onClick={() => fetchAnalytics(daysFilter)}
            disabled={loading}
            className="flex items-center space-x-2 px-3.5 py-2 bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 rounded-lg text-sm font-medium transition-colors"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="flex items-center space-x-2 p-4 bg-rose-500/10 border border-rose-500/20 rounded-xl text-rose-400 text-sm">
          <AlertTriangle className="w-5 h-5 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-slate-400">Total Inquiries</span>
            <div className="p-2 bg-indigo-500/10 text-indigo-400 rounded-lg">
              <TrendingUp className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-3">
            <span className="text-2xl font-bold text-white">{data ? data.total_executions : '—'}</span>
            <div className="text-xs text-slate-500 mt-0.5">
              {daysFilter ? `Last ${daysFilter} days across all accounts` : 'Across all tenant accounts'}
            </div>
          </div>
        </div>

        <div className="bg-slate-900 border border-slate-800 rounded-xl p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-slate-400">Execution Success Rate</span>
            <div className="p-2 bg-emerald-500/10 text-emerald-400 rounded-lg">
              <CheckCircle2 className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-3">
            <span className="text-2xl font-bold text-emerald-400">
              {data ? formatMetric(data.success_rate_percent, '%') : '—'}
            </span>
            <div className="text-xs text-slate-500 mt-0.5">
              {data
                ? `${data.completed_executions} completed / ${data.failed_executions} failed`
                : 'Awaiting telemetry'}
            </div>
          </div>
        </div>

        <div className="bg-slate-900 border border-slate-800 rounded-xl p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-slate-400">Avg Execution Latency</span>
            <div className="p-2 bg-cyan-500/10 text-cyan-400 rounded-lg">
              <Clock className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-3">
            <span className="text-2xl font-bold text-white">
              {data ? formatMetric(data.avg_latency_ms, ' ms') : '—'}
            </span>
            <div className="text-xs text-slate-500 mt-0.5">
              Median (p50): {data ? formatMetric(data.p50_latency_ms, ' ms') : '—'}
            </div>
          </div>
        </div>

        <div className="bg-slate-900 border border-slate-800 rounded-xl p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-slate-400">P95 Tail Latency</span>
            <div className="p-2 bg-amber-500/10 text-amber-400 rounded-lg">
              <Cpu className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-3">
            <span className="text-2xl font-bold text-amber-400">
              {data ? formatMetric(data.p95_latency_ms, ' ms') : '—'}
            </span>
            <div className="text-xs text-slate-500 mt-0.5">95th percentile response time</div>
          </div>
        </div>
      </div>

      {/* Charts Section */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
        {/* Execution Volume Timeline */}
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-sm">
          <div className="flex items-center space-x-3 mb-6">
            <div className="p-2.5 bg-indigo-500/10 text-indigo-400 rounded-lg">
              <BarChart3 className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-semibold text-white">Inquiry Volume Timeline</h2>
              <p className="text-xs text-slate-400">Inquiries processed over persisted execution dates</p>
            </div>
          </div>

          <div className="h-64">
            {data?.execution_timeline && data.execution_timeline.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                <LineChart data={data.execution_timeline} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="date" stroke="#64748b" tick={{ fontSize: 11 }} />
                  <YAxis stroke="#64748b" tick={{ fontSize: 11 }} allowDecimals={false} />
                  <Tooltip
                    contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', borderRadius: '8px' }}
                    labelStyle={{ color: '#e2e8f0', fontSize: '12px' }}
                  />
                  <Line
                    type="monotone"
                    dataKey="executions"
                    stroke="#6366f1"
                    strokeWidth={2.5}
                    dot={{ fill: '#6366f1', r: 4 }}
                    activeDot={{ r: 6 }}
                    isAnimationActive={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            ) : (
              <div className="h-full flex items-center justify-center text-xs text-slate-500">
                No execution history records available for this window.
              </div>
            )}
          </div>
        </div>

        {/* Cognitive Tool Frequency */}
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-sm">
          <div className="flex items-center space-x-3 mb-6">
            <div className="p-2.5 bg-cyan-500/10 text-cyan-400 rounded-lg">
              <Sliders className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-semibold text-white">Tool Invocation Breakdown</h2>
              <p className="text-xs text-slate-400">Frequency of persisted tool calls recorded by the agent</p>
            </div>
          </div>

          <div className="h-64">
            {toolData.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                <BarChart data={toolData} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="name" stroke="#64748b" tick={{ fontSize: 10 }} />
                  <YAxis stroke="#64748b" tick={{ fontSize: 11 }} allowDecimals={false} />
                  <Tooltip
                    contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', borderRadius: '8px' }}
                    labelStyle={{ color: '#e2e8f0', fontSize: '12px' }}
                  />
                  <Bar dataKey="count" radius={[4, 4, 0, 0]} fill="#6366f1" isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <div className="h-full flex items-center justify-center text-xs text-slate-500">
                No tool invocation data recorded for this window.
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Model Provider & Telemetry Cohort Reference */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-sm">
          <div className="flex items-center space-x-3 mb-4">
            <div className="p-2.5 bg-purple-500/10 text-purple-400 rounded-lg">
              <Layers className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-semibold text-white">Provider Usage Distribution</h2>
              <p className="text-xs text-slate-400">Model inference providers handling queries</p>
            </div>
          </div>

          <div className="space-y-3 mt-4">
            {providerEntries.length > 0 ? (
              providerEntries.map(([provider, count]) => (
                <div key={provider} className="flex items-center justify-between p-3 bg-slate-950 border border-slate-800 rounded-lg">
                  <div className="flex items-center space-x-2.5">
                    <span className="w-2.5 h-2.5 rounded-full bg-cyan-400" />
                    <span className="text-xs font-medium text-white capitalize">{provider}</span>
                  </div>
                  <span className="text-xs font-mono font-semibold text-slate-300">{count} calls</span>
                </div>
              ))
            ) : (
              <div className="py-6 text-center text-xs text-slate-500">
                No provider execution records available.
              </div>
            )}
          </div>
        </div>

        <div className="bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-sm">
          <div className="flex items-center space-x-3 mb-4">
            <div className="p-2.5 bg-emerald-500/10 text-emerald-400 rounded-lg">
              <GitBranch className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-semibold text-white">Telemetry Cohort Baselines</h2>
              <p className="text-xs text-slate-400">
                Mean aggregates computed from {data?.telemetry_records_count ?? 0} persisted telemetry rows
              </p>
            </div>
          </div>

          <div className="space-y-3 mt-4">
            <div className="flex items-center justify-between p-3 bg-slate-950 border border-slate-800 rounded-lg">
              <span className="text-xs text-slate-400">Cohort Mean Productivity Score</span>
              <span className="text-xs font-semibold text-white">
                {data?.benchmark_baseline_productivity !== null && data?.benchmark_baseline_productivity !== undefined
                  ? `${data.benchmark_baseline_productivity} / 100`
                  : 'N/A (No telemetry)'}
              </span>
            </div>
            <div className="flex items-center justify-between p-3 bg-slate-950 border border-slate-800 rounded-lg">
              <span className="text-xs text-slate-400">Cohort Mean Focus Hours / Day</span>
              <span className="text-xs font-semibold text-white">
                {data?.benchmark_baseline_focus_hours !== null && data?.benchmark_baseline_focus_hours !== undefined
                  ? `${data.benchmark_baseline_focus_hours} hrs`
                  : 'N/A (No telemetry)'}
              </span>
            </div>
            <div className="flex items-center justify-between p-3 bg-slate-950 border border-slate-800 rounded-lg">
              <span className="text-xs text-slate-400">User-Reported vs. Sample Rows</span>
              <span className="text-xs font-semibold text-white">
                {data?.user_reported_records_count ?? 0} live · {data?.synthetic_demo_records_count ?? 0} sample
              </span>
            </div>
            <div className="flex items-center justify-between p-3 bg-slate-950 border border-slate-800 rounded-lg">
              <span className="text-xs text-slate-400">Active Check-in Accounts</span>
              <span className="text-xs font-semibold text-white">
                {data?.active_checkin_users_count ?? 0} account(s)
              </span>
            </div>
            <div className="flex items-center justify-between p-3 bg-slate-950 border border-slate-800 rounded-lg">
              <span className="text-xs text-slate-400">Simulations &amp; Fallback Activity</span>
              <span className="text-xs font-semibold text-white">
                {data?.simulation_executions_count ?? 0} sim · {data?.fallback_executions_count ?? 0} fallback
              </span>
            </div>
            <div className="flex items-center justify-between p-3 bg-slate-950 border border-slate-800 rounded-lg">
              <span className="text-xs text-slate-400">Selected Analysis Window</span>
              <span className="text-xs font-semibold text-white">
                {daysFilter ? `Last ${daysFilter} days` : 'All persisted history'}
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Evaluated ML Pipeline Metrics, Clustering, Drift & Dataset Split */}
      {mlEval?.available && (
        <div className="space-y-6 pt-2">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 border-t border-slate-800 pt-6">
            <div>
              <h2 className="text-lg font-bold text-white tracking-tight">
                Evaluated ML Pipeline &amp; Cohort Validation Metrics
              </h2>
              <p className="text-xs text-slate-400">
                Computed directly from the offline evaluation reports (chronological holdout split; zero hardcoded placeholders).
              </p>
            </div>
            {mlEval.dataset && (
              <span className="inline-flex items-center px-3 py-1 rounded-full text-xs font-mono bg-indigo-500/10 text-indigo-300 border border-indigo-500/30 self-start">
                {mlEval.dataset.total_rows?.toLocaleString() ?? 'N/A'} rows · {mlEval.dataset.n_users ?? 'N/A'} users × {mlEval.dataset.n_days ?? 'N/A'} days
              </span>
            )}
          </div>

          {/* Dataset Dimensions & Split Methodology */}
          {mlEval.dataset && (
            <div className="bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-sm space-y-4">
              <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
                <div>
                  <h3 className="text-base font-semibold text-white">
                    Dataset Dimensions, Features &amp; Split Methodology
                  </h3>
                  <p className="text-xs text-slate-400">
                    Strict temporal partition ({mlEval.dataset.split_strategy || 'chronological_by_date'}) · Overlap detected:{' '}
                    <span className="text-emerald-400 font-semibold">
                      {mlEval.dataset.date_overlap_detected === false ? 'False (0 leakages)' : String(mlEval.dataset.date_overlap_detected)}
                    </span>
                  </p>
                </div>
                <span className="text-xs font-mono text-slate-300">
                  {mlEval.dataset.total_columns ?? '—'} raw cols · {mlEval.dataset.regression_feature_count ?? '—'} reg features ·{' '}
                  {mlEval.dataset.sequence_feature_count ?? '—'} LSTM features
                </span>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                {[
                  { label: 'Train Split (70%)', info: mlEval.dataset.train },
                  { label: 'Validation Split (15%)', info: mlEval.dataset.validation },
                  { label: 'Test Split (15%)', info: mlEval.dataset.test },
                ].map(({ label, info }) => (
                  <div key={label} className="p-4 bg-slate-950 border border-slate-800 rounded-lg space-y-1">
                    <p className="text-xs font-semibold text-indigo-300">{label}</p>
                    <p className="text-xl font-bold text-white tabular-nums">
                      {info?.row_count?.toLocaleString() ?? 'N/A'} rows
                    </p>
                    <p className="text-[11px] font-mono text-slate-400">
                      {info?.min_date ?? '—'} → {info?.max_date ?? '—'} ({info?.unique_dates ?? '—'} days)
                    </p>
                  </div>
                ))}
              </div>

              {mlEval.dataset.regression_features && mlEval.dataset.regression_features.length > 0 && (
                <div className="p-3.5 bg-slate-950 border border-slate-800 rounded-lg">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-2">
                    Engineered Model Input Features ({mlEval.dataset.regression_features.length})
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {mlEval.dataset.regression_features.map((feat) => (
                      <span
                        key={feat}
                        className="px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-[11px] font-mono text-slate-300"
                      >
                        {feat}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Regression & LSTM Comparison */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
            {mlEval.regression && (
              <div className="bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-sm space-y-4">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h3 className="text-base font-semibold text-white">Regression Model Evaluation</h3>
                    <p className="text-xs text-slate-400">
                      Selected: <span className="text-emerald-400 font-semibold">{mlEval.regression.selected_model}</span>{' '}
                      (Test MAE {mlEval.regression.test_metrics?.mae?.toFixed(3) ?? '—'} · RMSE{' '}
                      {mlEval.regression.test_metrics?.rmse?.toFixed(3) ?? '—'} · R²{' '}
                      {mlEval.regression.test_metrics?.r2?.toFixed(4) ?? '—'})
                    </p>
                  </div>
                </div>

                {regChartData.length > 0 && (
                  <div className="h-48">
                    <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                      <BarChart data={regChartData} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                        <XAxis dataKey="name" stroke="#64748b" tick={{ fontSize: 10 }} />
                        <YAxis stroke="#64748b" tick={{ fontSize: 10 }} />
                        <Tooltip
                          contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', borderRadius: '8px' }}
                          labelStyle={{ color: '#e2e8f0', fontSize: '12px' }}
                        />
                        <Bar dataKey="rmse" name="Val RMSE" fill="#818cf8" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                        <Bar dataKey="mae" name="Val MAE" fill="#22d3ee" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}

                <div className="overflow-x-auto">
                  <table className="w-full text-xs text-left">
                    <thead className="text-[10px] uppercase text-slate-400 border-b border-slate-800">
                      <tr>
                        <th className="py-2 pr-2">Model</th>
                        <th className="py-2 px-2">Val MAE</th>
                        <th className="py-2 px-2">Val RMSE</th>
                        <th className="py-2 px-2">Val R²</th>
                        <th className="py-2 pl-2">Test R²</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/60 text-slate-300 font-mono">
                      {(mlEval.regression.candidates || []).map((c) => (
                        <tr key={c.model_name}>
                          <td className="py-2 pr-2 font-sans text-slate-200">{c.model_name}</td>
                          <td className="py-2 px-2">{c.val_metrics?.mae?.toFixed(3) ?? '—'}</td>
                          <td className="py-2 px-2">{c.val_metrics?.rmse?.toFixed(3) ?? '—'}</td>
                          <td className="py-2 px-2">{c.val_metrics?.r2?.toFixed(4) ?? '—'}</td>
                          <td className="py-2 pl-2 text-emerald-400">
                            {c.test_metrics?.r2 !== null && c.test_metrics?.r2 !== undefined
                              ? c.test_metrics.r2.toFixed(4)
                              : 'Holdout-locked'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {mlEval.temporal_lstm && (
              <div className="bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-sm space-y-4">
                <div>
                  <h3 className="text-base font-semibold text-white">LSTM &amp; Next-Day Forecasting Evaluation</h3>
                  <p className="text-xs text-slate-400">
                    Selected: <span className="text-cyan-400 font-semibold">{mlEval.temporal_lstm.selected_model}</span>{' '}
                    (Test MAE {mlEval.temporal_lstm.test_metrics?.mae?.toFixed(3) ?? '—'} · RMSE{' '}
                    {mlEval.temporal_lstm.test_metrics?.rmse?.toFixed(3) ?? '—'} · R²{' '}
                    {mlEval.temporal_lstm.test_metrics?.r2?.toFixed(4) ?? '—'})
                  </p>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full text-xs text-left">
                    <thead className="text-[10px] uppercase text-slate-400 border-b border-slate-800">
                      <tr>
                        <th className="py-2 pr-2">Forecaster</th>
                        <th className="py-2 px-2">Val RMSE</th>
                        <th className="py-2 px-2">Test MAE</th>
                        <th className="py-2 px-2">Test RMSE</th>
                        <th className="py-2 pl-2">Test R²</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/60 text-slate-300 font-mono">
                      {(mlEval.temporal_lstm.candidates || []).map((c) => (
                        <tr key={c.key}>
                          <td className="py-2 pr-2 font-sans text-slate-200">{c.name}</td>
                          <td className="py-2 px-2">{c.val_metrics?.rmse?.toFixed(3) ?? '—'}</td>
                          <td className="py-2 px-2">{c.test_metrics?.mae?.toFixed(3) ?? '—'}</td>
                          <td className="py-2 px-2">{c.test_metrics?.rmse?.toFixed(3) ?? '—'}</td>
                          <td className="py-2 pl-2 text-cyan-300">{c.test_metrics?.r2?.toFixed(4) ?? '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {mlEval.temporal_lstm.sequence_counts?.primary_l7 && (
                  <p className="text-[11px] text-slate-400 font-mono bg-slate-950 border border-slate-800 rounded-lg p-3">
                    L=7 sequences: {mlEval.temporal_lstm.sequence_counts.primary_l7.train_sequences} train /{' '}
                    {mlEval.temporal_lstm.sequence_counts.primary_l7.val_sequences} val /{' '}
                    {mlEval.temporal_lstm.sequence_counts.primary_l7.test_sequences} test · Leakage-free causal window
                  </p>
                )}
              </div>
            )}
          </div>

          {/* K-Means Clustering & Drift Detection Metrics */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
            {mlEval.clustering && (
              <div className="bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-sm space-y-4">
                <div>
                  <h3 className="text-base font-semibold text-white">K-Means Clustering &amp; Silhouette Scores</h3>
                  <p className="text-xs text-slate-400">
                    Daily and user-level unsupervised clustering benchmarked across candidate k with multi-seed ARI stability.
                  </p>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  {mlEval.clustering.daily?.metric_optimal_k2 && (
                    <div className="p-3.5 bg-slate-950 border border-slate-800 rounded-lg space-y-1">
                      <p className="text-xs font-semibold text-indigo-300">Daily Clustering (k=2 Optimal)</p>
                      <p className="text-sm font-mono text-white">
                        Silhouette: {mlEval.clustering.daily.metric_optimal_k2.silhouette_score.toFixed(4)}
                      </p>
                      <p className="text-[11px] font-mono text-slate-400">
                        DB: {mlEval.clustering.daily.metric_optimal_k2.davies_bouldin_score.toFixed(4)} · Mean ARI:{' '}
                        {mlEval.clustering.daily.metric_optimal_k2.stability_mean_ari.toFixed(4)}
                      </p>
                    </div>
                  )}
                  {mlEval.clustering.user_level?.primary_selected_k2 && (
                    <div className="p-3.5 bg-slate-950 border border-slate-800 rounded-lg space-y-1">
                      <p className="text-xs font-semibold text-emerald-300">User Archetypes (k=2 Selected)</p>
                      <p className="text-sm font-mono text-white">
                        Silhouette: {mlEval.clustering.user_level.primary_selected_k2.silhouette_score.toFixed(4)}
                      </p>
                      <p className="text-[11px] font-mono text-slate-400">
                        DB: {mlEval.clustering.user_level.primary_selected_k2.davies_bouldin_score.toFixed(4)} · Mean ARI:{' '}
                        {mlEval.clustering.user_level.primary_selected_k2.stability_mean_ari.toFixed(4)}
                      </p>
                    </div>
                  )}
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full text-xs text-left">
                    <thead className="text-[10px] uppercase text-slate-400 border-b border-slate-800">
                      <tr>
                        <th className="py-2 pr-2">Daily k</th>
                        <th className="py-2 px-2">Silhouette</th>
                        <th className="py-2 px-2">Davies-Bouldin</th>
                        <th className="py-2 pl-2">Calinski-Harabasz</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/60 text-slate-300 font-mono">
                      {(mlEval.clustering.daily?.candidate_k_evaluations || []).slice(0, 5).map((row) => (
                        <tr key={`daily-k-${row.k}`}>
                          <td className="py-1.5 pr-2">k={row.k}</td>
                          <td className="py-1.5 px-2 text-indigo-300">{row.silhouette.toFixed(4)}</td>
                          <td className="py-1.5 px-2">{row.davies_bouldin.toFixed(4)}</td>
                          <td className="py-1.5 pl-2">{row.calinski_harabasz.toFixed(2)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {mlEval.drift?.scenarios_evaluated && (
              <div className="bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-sm space-y-4">
                <div>
                  <h3 className="text-base font-semibold text-white">Behavioural Drift Detection Benchmark</h3>
                  <p className="text-xs text-slate-400">
                    Mann-Whitney U + Benjamini-Hochberg FDR + Cohen&apos;s d + PSI evaluated across 4 controlled scenarios.
                  </p>
                </div>

                <div className="space-y-2.5 text-xs">
                  {mlEval.drift.scenarios_evaluated.stable_control && (
                    <div className="flex items-center justify-between p-3 bg-slate-950 border border-slate-800 rounded-lg">
                      <span className="text-slate-300">Stable Control False Alarm Rate</span>
                      <span className="font-mono font-semibold text-emerald-400">
                        {(mlEval.drift.scenarios_evaluated.stable_control.false_alarm_rate * 100).toFixed(1)}% ({mlEval.drift.scenarios_evaluated.stable_control.false_alarms}/{mlEval.drift.scenarios_evaluated.stable_control.valid_tests})
                      </span>
                    </div>
                  )}
                  {mlEval.drift.scenarios_evaluated.focus_drop && (
                    <div className="flex items-center justify-between p-3 bg-slate-950 border border-slate-800 rounded-lg">
                      <span className="text-slate-300">Focus Drop Sensitivity (Unrelated FPR)</span>
                      <span className="font-mono font-semibold text-cyan-300">
                        {(mlEval.drift.scenarios_evaluated.focus_drop.detection_rate_sensitivity * 100).toFixed(1)}% (FPR {(mlEval.drift.scenarios_evaluated.focus_drop.unrelated_features_fpr * 100).toFixed(1)}%)
                      </span>
                    </div>
                  )}
                  {mlEval.drift.scenarios_evaluated.stress_spike && (
                    <div className="flex items-center justify-between p-3 bg-slate-950 border border-slate-800 rounded-lg">
                      <span className="text-slate-300">Stress Spike Sensitivity (Unrelated FPR)</span>
                      <span className="font-mono font-semibold text-cyan-300">
                        {(mlEval.drift.scenarios_evaluated.stress_spike.detection_rate_sensitivity * 100).toFixed(1)}% (FPR {(mlEval.drift.scenarios_evaluated.stress_spike.unrelated_features_fpr * 100).toFixed(1)}%)
                      </span>
                    </div>
                  )}
                  {mlEval.drift.scenarios_evaluated.recovery_and_return_to_baseline && (
                    <div className="flex items-center justify-between p-3 bg-slate-950 border border-slate-800 rounded-lg">
                      <span className="text-slate-300">Recovery Return-to-Baseline Verification</span>
                      <span className="font-mono font-semibold text-white">
                        {(mlEval.drift.scenarios_evaluated.recovery_and_return_to_baseline.return_to_baseline_rate * 100).toFixed(1)}% ({mlEval.drift.scenarios_evaluated.recovery_and_return_to_baseline.return_to_baseline_verified_count} users)
                      </span>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
