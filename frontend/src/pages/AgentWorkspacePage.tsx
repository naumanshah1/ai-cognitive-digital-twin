import React, { useState, useEffect, useCallback, useMemo } from 'react';
import { Link } from 'react-router-dom';
import {
  Bot,
  Send,
  Sparkles,
  Terminal,
  Copy,
  Check,
  Zap,
  Layers,
  HelpCircle,
  History,
  RefreshCw,
  Clock,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useDemo } from '../context/DemoContext';
import { apiClient, ApiClientError } from '../services/api';
import type {
  AgentRunResponse,
  HistoryDetailResponse,
  HistoryItem,
} from '../types/api';
import { StatusBadge } from '../components/common/StatusBadge';
import { LoadingSpinner } from '../components/common/LoadingSpinner';
import { ErrorAlert } from '../components/common/ErrorAlert';
import { EmptyState } from '../components/common/EmptyState';
import {
  ExecutionSnapshotSections,
  type NormalizedToolEntry,
} from '../components/history/ExecutionSnapshotSections';

interface PromptPreset {
  tool: string;
  label: string;
  prompt: string;
}

export const AgentWorkspacePage: React.FC = () => {
  const { user, loadingUser } = useAuth();
  const { isExplicitDemo, activePersona, setDemoMode } = useDemo();

  const samplePrompts: PromptPreset[] = useMemo(() => {
    const subject = isExplicitDemo
      ? activePersona.name
      : user?.display_name || user?.username || 'my account';
    return [
      {
        tool: 'get_behavioral_summary',
        label: 'Behavioural Summary',
        prompt: `Retrieve an empirical behavioural summary for ${subject} over the past 14 days and synthesize daily focus hours, sleep recovery, and productivity patterns.`,
      },
      {
        tool: 'detect_behavioral_drift',
        label: 'Drift Analysis',
        prompt: `Evaluate longitudinal behavioural drift for ${subject} comparing 14-day baseline reference against 7-day comparison window using Mann-Whitney U and Benjamini-Hochberg FDR control.`,
      },
      {
        tool: 'generate_recommendations',
        label: 'Recommendations',
        prompt: `Generate prioritized evidence-based recommendations for ${subject} grounded strictly in recorded telemetry observations.`,
      },
      {
        tool: 'run_what_if_simulation',
        label: 'What-If Simulation',
        prompt: `Run a retrospective what-if simulation for ${subject} to evaluate how hypothetical focus and interruption changes affect predicted productivity.`,
      },
      {
        tool: 'predict_productivity',
        label: 'Productivity Prediction',
        prompt: `Predict retrospective productivity score for ${subject} using the Champion Linear Regression estimator and state model provenance.`,
      },
    ];
  }, [isExplicitDemo, activePersona.name, user?.display_name, user?.username]);

  const [prompt, setPrompt] = useState(samplePrompts[0].prompt);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AgentRunResponse | null>(null);

  const [historyLoading, setHistoryLoading] = useState<boolean>(true);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [historyItems, setHistoryItems] = useState<HistoryItem[]>([]);
  const [historyTotal, setHistoryTotal] = useState<number>(0);

  const [selectedDetail, setSelectedDetail] = useState<HistoryDetailResponse | null>(null);
  const [detailLoading, setDetailLoading] = useState<boolean>(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  const [copied, setCopied] = useState(false);

  const loadHistory = useCallback(async () => {
    if (loadingUser) return;

    if (isExplicitDemo) {
      setHistoryLoading(false);
      setHistoryError(null);
      return;
    }

    if (!user) {
      setHistoryItems([]);
      setHistoryTotal(0);
      setHistoryLoading(false);
      setHistoryError('Authenticated session required to load execution history.');
      return;
    }

    setHistoryLoading(true);
    setHistoryError(null);

    try {
      const res = await apiClient.getExecutionHistory({ limit: 8 });
      setHistoryItems(res.items || []);
      setHistoryTotal(res.total ?? (res.items?.length || 0));
    } catch (err: unknown) {
      const msg =
        err instanceof ApiClientError
          ? err.message
          : err instanceof Error
          ? err.message
          : 'Unable to load persisted execution history.';
      setHistoryItems([]);
      setHistoryTotal(0);
      setHistoryError(msg);
    } finally {
      setHistoryLoading(false);
    }
  }, [loadingUser, isExplicitDemo, user]);

  useEffect(() => {
    setResult(null);
    setError(null);
    setSelectedDetail(null);
    setDetailError(null);
    void loadHistory();
  }, [user?.id, isExplicitDemo, loadHistory]);

  const handleSubmit = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!prompt.trim() || loading || isExplicitDemo) return;

    setLoading(true);
    setError(null);
    setSelectedDetail(null);
    setDetailError(null);

    try {
      // Never pass client target_user_id in live mode; backend binds principal from auth session
      const res = await apiClient.runAgent({
        goal: prompt.trim(),
      });
      setResult(res);
      void loadHistory();
    } catch (err: unknown) {
      const msg =
        err instanceof ApiClientError
          ? err.message
          : err instanceof Error
          ? err.message
          : 'Agent execution failed';
      setError(msg);
    } finally {
      setLoading(false);
    }
  };

  const handleInspectHistoryItem = async (requestId: string) => {
    if (isExplicitDemo) return;
    setDetailLoading(true);
    setDetailError(null);
    try {
      const detail = await apiClient.getHistoryDetail(requestId);
      setSelectedDetail(detail);
      setResult(null);
    } catch (err: unknown) {
      const msg =
        err instanceof ApiClientError
          ? err.message
          : err instanceof Error
          ? err.message
          : 'Unable to load execution detail.';
      setDetailError(msg);
    } finally {
      setDetailLoading(false);
    }
  };

  // Explicit Demo fixture (rendered strictly under isExplicitDemo)
  const demoSampleRun = activePersona.sampleAgentHistory?.[0];

  // Active display model in live mode: latest live run (`result`) OR selected persisted history detail (`selectedDetail`)
  const activeLiveTools = useMemo<NormalizedToolEntry[]>(() => {
    if (result) {
      return (result.execution_trace_summary || [])
        .filter(
          (t) =>
            t.step === 'execute_tools' ||
            t.step === 'execute_tool' ||
            t.step === 'policy_rejected' ||
            Boolean(t.tool_name || t.tool),
        )
        .map((t) => {
          const st = String(t.status || 'UNKNOWN').toUpperCase();
          return {
            toolName: String(t.tool_name || t.tool || 'unknown'),
            status: st,
            executed: t.executed !== undefined ? Boolean(t.executed) : st !== 'REJECTED',
            durationMs:
              typeof t.duration_ms === 'number' && Number.isFinite(t.duration_ms)
                ? t.duration_ms
                : null,
            dataSource: t.data_source ? String(t.data_source) : undefined,
            trainingDataSource: t.training_data_source ? String(t.training_data_source) : undefined,
            personalizationScope: t.personalization_scope
              ? String(t.personalization_scope)
              : undefined,
            errorMessage: typeof t.error_message === 'string' ? t.error_message : undefined,
          };
        });
    }
    if (selectedDetail) {
      return (selectedDetail.tools_called || []).map((t) => {
        const st = String(t.status || 'UNKNOWN').toUpperCase();
        return {
          toolName: t.tool_name,
          status: st,
          executed: t.executed !== undefined ? Boolean(t.executed) : st !== 'REJECTED',
          durationMs:
            typeof t.duration_ms === 'number' && Number.isFinite(t.duration_ms)
              ? t.duration_ms
              : null,
          dataSource: t.data_source ?? undefined,
          trainingDataSource: t.training_data_source ?? undefined,
          personalizationScope: t.personalization_scope ?? undefined,
          errorMessage: t.error_message ?? undefined,
        };
      });
    }
    return [];
  }, [result, selectedDetail]);

  const activeSummaryText = isExplicitDemo
    ? demoSampleRun?.summary || ''
    : result
    ? result.summary
    : selectedDetail
    ? selectedDetail.findings_summary || ''
    : '';

  const handleCopyResponse = () => {
    if (!activeSummaryText) return;
    navigator.clipboard.writeText(activeSummaryText);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const activeProvider = isExplicitDemo
    ? demoSampleRun?.provider || 'synthetic_demo_fixture'
    : result?.provider || selectedDetail?.provider || 'Session Bound';
  const activeExecutionMode = isExplicitDemo
    ? 'synthetic_demo'
    : result?.execution_mode || selectedDetail?.execution_mode || null;
  const activeModel = isExplicitDemo
    ? 'demo_fixture'
    : result?.model || selectedDetail?.model || null;
  const isFallbackProvider =
    Boolean(selectedDetail?.fallback_used) ||
    activeProvider === 'deterministic_fallback' ||
    activeExecutionMode === 'deterministic_fallback';

  const activeDataSource = result?.data_source ?? selectedDetail?.data_source ?? null;
  const activeTrainingSource =
    result?.training_data_source ?? selectedDetail?.training_data_source ?? null;
  const activeScope =
    result?.personalization_scope ?? selectedDetail?.personalization_scope ?? null;

  if (!isExplicitDemo && loadingUser) {
    return <LoadingSpinner message="Loading authenticated agent workspace..." fullHeight />;
  }

  return (
    <div className="space-y-8">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="inline-flex items-center space-x-2 px-3 py-1 rounded-full text-xs font-semibold bg-indigo-500/10 text-indigo-400 border border-indigo-500/20 mb-2">
            <Bot className="w-3.5 h-3.5" />
            <span>
              {isExplicitDemo
                ? `Synthetic Demo Preview · ${activePersona.name}`
                : 'Autonomous LangGraph Orchestrator · Live Session'}
            </span>
          </div>
          <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-slate-900 dark:text-white">
            AI Agent Workspace
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1 max-w-3xl">
            Interactive LangGraph orchestrator connected to your authenticated behavioural telemetry, verified tool
            evidence checks, and persisted execution audit trail.
          </p>
        </div>

        {/* Account & Provider Context */}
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
            <Layers className="w-4 h-4 text-indigo-500 shrink-0" />
            <div>
              <div className="font-semibold text-slate-700 dark:text-slate-300">
                {isExplicitDemo
                  ? `${activePersona.name} (Synthetic Demo)`
                  : user?.display_name || user?.username || 'Live Account Data'}
              </div>
              <div className="text-[11px] text-slate-400 font-mono">
                Provider: {activeProvider}
                {activeExecutionMode ? ` (${activeExecutionMode})` : ''}
              </div>
            </div>
          </div>
        </div>
      </div>

      {error && <ErrorAlert title="Agent Invocation Notice" message={error} />}
      {detailError && <ErrorAlert title="Execution Detail Error" message={detailError} />}

      {/* Suggested Tool Inquiries */}
      <div className="space-y-2">
        <div className="text-xs font-semibold text-slate-500 dark:text-slate-400 flex items-center gap-1.5">
          <Zap className="w-3.5 h-3.5 text-amber-400" />
          <span>Registered Agent Tool Inquiries</span>
        </div>
        <div className="flex flex-wrap gap-2">
          {samplePrompts.map((p, idx) => (
            <button
              key={idx}
              type="button"
              onClick={() => setPrompt(p.prompt)}
              className="inline-flex items-center space-x-1.5 px-3 py-1.5 rounded-xl text-xs font-medium border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 hover:border-indigo-500/50 hover:bg-slate-50 dark:hover:bg-slate-800 text-slate-700 dark:text-slate-300 transition shadow-xs"
            >
              <Terminal className="w-3.5 h-3.5 text-indigo-500" />
              <span>{p.label}</span>
            </button>
          ))}
        </div>
      </div>

      {/* Input Composer (Disabled synthetic run submission in explicit demo preview) */}
      <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-5 shadow-xs">
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="agent-goal-input" className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1.5">
              Natural Language Objective (Agent Goal)
            </label>
            <textarea
              id="agent-goal-input"
              rows={3}
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              className="w-full px-3.5 py-2.5 text-xs rounded-xl border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-indigo-500 leading-relaxed font-sans"
              placeholder="Formulate behavioural analysis, drift, recommendation, or simulation objective..."
              required
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <div className="flex items-center space-x-3 text-xs text-slate-400">
              <span className="font-mono bg-slate-100 dark:bg-slate-800 px-2 py-0.5 rounded text-[11px]">
                5 Tools Registered
              </span>
              <span>Session-Bound Execution &amp; Verification Lifecycle Active</span>
            </div>

            <div className="flex items-center space-x-2">
              <button
                type="button"
                onClick={() => setPrompt('')}
                className="px-3 py-2 text-xs font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300"
              >
                Clear
              </button>

              <button
                type="submit"
                disabled={loading || !prompt.trim() || isExplicitDemo}
                className="inline-flex items-center space-x-2 px-4 py-2 text-xs font-semibold rounded-xl text-white bg-indigo-600 hover:bg-indigo-500 shadow-md shadow-indigo-600/30 transition disabled:opacity-50"
              >
                <Send className="w-3.5 h-3.5" />
                <span>{loading ? 'Orchestrating Tools...' : 'Execute Agent Turn'}</span>
              </button>
            </div>
          </div>
        </form>
      </div>

      {/* EXPLICIT DEMO PREVIEW */}
      {isExplicitDemo && (
        <div className="space-y-6">
          <div className="rounded-xl bg-cyan-500/10 border border-cyan-500/30 p-4 text-xs text-cyan-200">
            <strong className="uppercase tracking-wider mr-2">Synthetic Demo Mode:</strong>
            Displaying illustrative persona trace for <strong>{activePersona.name}</strong> (synthetic_demo_telemetry). Live persisted history and DB execution are isolated from demo fixtures.
          </div>

          {demoSampleRun && (
            <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs space-y-4">
              <div className="flex items-center justify-between">
                <h3 className="text-base font-bold text-slate-900 dark:text-white">
                  Demo Sample Trace ({demoSampleRun.requestId})
                </h3>
                <span className="text-[11px] font-mono px-2.5 py-0.5 rounded-full bg-cyan-500/20 text-cyan-300 border border-cyan-500/30">
                  Synthetic Demo Fixture
                </span>
              </div>
              <p className="text-xs sm:text-sm text-slate-700 dark:text-slate-300 p-4 rounded-xl bg-slate-50 dark:bg-slate-950/60 border border-slate-200/60 dark:border-slate-800">
                {demoSampleRun.summary}
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs font-mono">
                {demoSampleRun.toolsCalled.map((t, idx) => (
                  <div
                    key={idx}
                    className="p-3 rounded-xl border border-slate-200 dark:border-slate-800 flex items-center justify-between"
                  >
                    <span>{t.toolName}</span>
                    <span className="text-cyan-400">{t.durationMs} ms · DEMO</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* LIVE EXECUTION RESULT OR INSPECTED HISTORY DETAIL */}
      {!isExplicitDemo && (detailLoading ? (
        <LoadingSpinner message="Loading execution audit detail..." />
      ) : result || selectedDetail ? (
        <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs space-y-6">
          {/* Header Metadata */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-100 dark:border-slate-800 pb-4">
            <div className="flex items-center space-x-2.5">
              <Sparkles className="w-5 h-5 text-indigo-500" />
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="text-base font-bold text-slate-900 dark:text-white">
                    {result ? 'Agent Synthesis & Execution Trace' : 'Persisted Execution Detail'}
                  </h3>
                  <StatusBadge
                    status={result ? result.status : selectedDetail!.status}
                    size="sm"
                  />
                  {isFallbackProvider && (
                    <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-300 border border-amber-500/30">
                      Deterministic Fallback Active
                    </span>
                  )}
                </div>
                <p className="text-xs text-slate-500 dark:text-slate-400 font-mono mt-0.5">
                  Request: {result ? result.request_id : selectedDetail!.request_id} · Latency:{' '}
                  {((result ? result.execution_latency : selectedDetail!.execution_latency) * 1000).toFixed(0)} ms
                  {activeModel ? ` · Model: ${activeModel}` : ''}
                </p>
              </div>
            </div>

            <button
              type="button"
              onClick={handleCopyResponse}
              className="inline-flex items-center space-x-1.5 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-xs font-medium text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700 transition self-start"
            >
              {copied ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
              <span>{copied ? 'Copied' : 'Copy Synthesis'}</span>
            </button>
          </div>

          <ExecutionSnapshotSections
            summary={activeSummaryText}
            findings={result ? result.findings : selectedDetail?.findings ?? null}
            findingsCount={result ? result.findings.length : selectedDetail?.findings_count ?? 0}
            recommendations={
              result ? result.recommendations : selectedDetail?.recommendations ?? null
            }
            recommendationsCount={
              result ? result.recommendations.length : selectedDetail?.recommendations_count ?? 0
            }
            simulationResult={
              result ? result.simulation_result : selectedDetail?.simulation_result ?? null
            }
            simulationPerformed={
              result ? Boolean(result.simulation_result) : selectedDetail?.simulation_performed ?? false
            }
            verification={result ? result.verification : selectedDetail?.verification ?? null}
            verificationPassed={
              result ? result.verification?.is_verified : selectedDetail?.verification_passed
            }
            executionStatus={result ? result.status : selectedDetail?.status}
            dataSource={activeDataSource}
            trainingDataSource={activeTrainingSource}
            personalizationScope={activeScope}
            tools={activeLiveTools}
            disclaimer={result ? result.disclaimer : selectedDetail?.disclaimer ?? null}
            providerMode={selectedDetail?.provider_mode ?? (result ? `${result.execution_mode}:${result.model}` : null)}
            fallbackUsed={
              result ? isFallbackProvider : selectedDetail?.fallback_used ?? (isFallbackProvider ? true : null)
            }
            errorCategory={result?.error?.category ?? selectedDetail?.error?.category ?? selectedDetail?.error_category}
            errorMessage={result?.error?.message ?? selectedDetail?.error?.message ?? selectedDetail?.error_message}
          />
        </div>
      ) : null)}

      {/* LIVE PERSISTED EXECUTION HISTORY LIST */}
      {!isExplicitDemo && (
        <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <div>
              <h3 className="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
                <History className="w-4 h-4 text-indigo-400" />
                <span>Persisted Execution History ({historyTotal})</span>
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Select any recorded execution to inspect user-scoped tool traces, verification, and provenance.
              </p>
            </div>
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => void loadHistory()}
                disabled={historyLoading}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-700 text-xs text-slate-300 hover:bg-slate-800 transition"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${historyLoading ? 'animate-spin' : ''}`} />
                <span>Refresh History</span>
              </button>
              <Link
                to="/app/history"
                className="text-xs font-semibold text-indigo-400 hover:underline"
              >
                Full Audit Log →
              </Link>
            </div>
          </div>

          {historyError ? (
            <ErrorAlert
              title="Unable to Load Execution History"
              message={historyError}
              onRetry={() => void loadHistory()}
            />
          ) : historyLoading ? (
            <LoadingSpinner message="Loading persisted execution history..." />
          ) : historyItems.length === 0 ? (
            <EmptyState
              title="No Agent Executions Recorded Yet"
              description="Submit an analytical goal above to run your LangGraph twin against your persisted behavioural telemetry and record an audit entry."
            />
          ) : (
            <div className="divide-y divide-slate-800">
              {historyItems.map((item) => (
                <div
                  key={item.id}
                  className="py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs"
                >
                  <div className="space-y-1 min-w-0">
                    <div className="font-semibold text-slate-900 dark:text-slate-100 line-clamp-1">
                      {item.user_goal}
                    </div>
                    <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400 font-mono">
                      <span>{item.request_id}</span>
                      <span>•</span>
                      <span className="inline-flex items-center gap-1">
                        <Clock className="w-3 h-3" />
                        {new Date(item.created_at).toLocaleString()}
                      </span>
                      <span>•</span>
                      <span>{(item.execution_latency * 1000).toFixed(0)} ms</span>
                      <span>•</span>
                      <span>Provider: {item.provider}</span>
                      <span>•</span>
                      <span className={item.verification_passed ? 'text-emerald-400' : 'text-amber-400'}>
                        {item.verification_passed ? 'VERIFIED' : 'UNVERIFIED'}
                      </span>
                    </div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <StatusBadge status={item.status} size="sm" />
                    <button
                      type="button"
                      onClick={() => void handleInspectHistoryItem(item.request_id)}
                      className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-indigo-300 font-medium transition"
                    >
                      Inspect Trace
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Transparency Note */}
      <div className="rounded-2xl bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-800 p-5 text-xs text-slate-600 dark:text-slate-400 space-y-2">
        <div className="flex items-center space-x-2 font-semibold text-slate-800 dark:text-slate-200">
          <HelpCircle className="w-4 h-4 text-indigo-500" />
          <span>Execution Transparency &amp; Isolation</span>
        </div>
        <p className="leading-relaxed">
          All live agent executions derive target identity exclusively from your authenticated session and record
          immutable audit entries with explicit verification, provider/fallback attribution, and provenance metadata.
        </p>
      </div>
    </div>
  );
};
