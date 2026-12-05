import React from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Lightbulb,
  ShieldAlert,
  ShieldCheck,
  Sliders,
  Terminal,
} from 'lucide-react';
import type {
  RecommendationItem,
  SimulationResult,
  VerificationData,
} from '../../types/api';

export interface NormalizedToolEntry {
  toolName: string;
  status: string;
  executed: boolean;
  durationMs: number | null;
  dataSource?: string | null;
  trainingDataSource?: string | null;
  personalizationScope?: string | null;
  errorMessage?: string | null;
}

export interface ExecutionSnapshotSectionsProps {
  summary?: string | null;
  findings?: string[] | null;
  findingsCount?: number;
  recommendations?: RecommendationItem[] | null;
  recommendationsCount?: number;
  simulationResult?: SimulationResult | null;
  simulationPerformed?: boolean;
  verification?: VerificationData | null;
  verificationPassed?: boolean;
  executionStatus?: string;
  dataSource?: string | null;
  trainingDataSource?: string | null;
  personalizationScope?: string | null;
  tools: NormalizedToolEntry[];
  disclaimer?: string | null;
  providerMode?: string | null;
  fallbackUsed?: boolean | null;
  errorCategory?: string | null;
  errorMessage?: string | null;
}

const verificationBannerMeta = (
  isVerified: boolean | null | undefined,
  verificationStatus?: string,
  executionStatus?: string,
): {
  label: string;
  headline: string;
  boxClass: string;
  textClass: string;
} => {
  const normStatus = (verificationStatus || '').toLowerCase();
  const normExec = (executionStatus || '').toUpperCase();

  if (isVerified === true && normExec !== 'FAILED' && normExec !== 'REJECTED') {
    return {
      label: (verificationStatus || 'VERIFIED').toUpperCase(),
      headline: 'Agent Claims Verified Against Tool Evidence',
      boxClass: 'bg-emerald-500/10 border-emerald-500/25',
      textClass: 'text-emerald-400',
    };
  }
  if (normStatus === 'insufficient_evidence') {
    return {
      label: 'INSUFFICIENT_EVIDENCE',
      headline: 'Insufficient Telemetry Evidence for Complete Analytical Verification',
      boxClass: 'bg-amber-500/10 border-amber-500/30',
      textClass: 'text-amber-300',
    };
  }
  if (normStatus === 'partially_verified' || normExec === 'PARTIAL') {
    return {
      label: (verificationStatus || 'PARTIALLY_VERIFIED').toUpperCase(),
      headline: 'Partial Execution — Some Tool Outputs or Claims Could Not Be Verified',
      boxClass: 'bg-amber-500/10 border-amber-500/30',
      textClass: 'text-amber-300',
    };
  }
  if (normExec === 'REJECTED' || normStatus === 'rejected') {
    return {
      label: 'REJECTED',
      headline: 'Execution or Tool Action Rejected by Policy Safeguards',
      boxClass: 'bg-rose-500/10 border-rose-500/30',
      textClass: 'text-rose-300',
    };
  }
  if (normStatus === 'non_analytical_clarification') {
    return {
      label: 'NON_ANALYTICAL_CLARIFICATION',
      headline: 'Clarification Needed Before Running Analytical Tools',
      boxClass: 'bg-slate-800/80 border-slate-700',
      textClass: 'text-slate-300',
    };
  }
  return {
    label: (verificationStatus || 'UNVERIFIED').toUpperCase(),
    headline: 'Claims Not Verified Against Measured Telemetry',
    boxClass: 'bg-rose-500/10 border-rose-500/30',
    textClass: 'text-rose-300',
  };
};

const toolStatusColor = (status: string, executed: boolean): { dot: string; text: string } => {
  if (!executed || ['REJECTED', 'FAILED', 'ERROR'].includes(status.toUpperCase())) {
    return { dot: 'bg-rose-400', text: 'text-rose-400' };
  }
  if (['INSUFFICIENT_DATA', 'PARTIAL', 'SKIPPED'].includes(status.toUpperCase())) {
    return { dot: 'bg-amber-400', text: 'text-amber-400' };
  }
  return { dot: 'bg-emerald-400', text: 'text-emerald-400' };
};

export const ExecutionSnapshotSections: React.FC<ExecutionSnapshotSectionsProps> = ({
  summary,
  findings,
  findingsCount = 0,
  recommendations,
  recommendationsCount = 0,
  simulationResult,
  simulationPerformed = false,
  verification,
  verificationPassed = false,
  executionStatus,
  dataSource,
  trainingDataSource,
  personalizationScope,
  tools,
  disclaimer,
  providerMode,
  fallbackUsed,
  errorCategory,
  errorMessage,
}) => {
  const hasDetailedVerification = verification !== undefined && verification !== null;
  const verifMeta = hasDetailedVerification
    ? verificationBannerMeta(
        verification.is_verified,
        verification.verification_status,
        executionStatus,
      )
    : null;

  return (
    <div className="space-y-5">
      {/* Safe Error Strip */}
      {errorMessage && (
        <div className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-200 flex items-start gap-2.5">
          <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
          <div>
            <div className="font-semibold">
              Execution Diagnostic ({errorCategory || 'ERROR'}):
            </div>
            <p className="mt-0.5">{errorMessage}</p>
          </div>
        </div>
      )}

      {/* Executive Summary */}
      <div className="p-4 rounded-xl bg-slate-50 dark:bg-slate-950/60 border border-slate-200/60 dark:border-slate-800 text-xs sm:text-sm text-slate-700 dark:text-slate-300 leading-relaxed whitespace-pre-wrap">
        {summary || 'No summary text recorded for this execution.'}
      </div>

      {/* Verification Status & Diagnostics */}
      {hasDetailedVerification && verifMeta ? (
        <div className={`p-4 rounded-xl border text-xs space-y-2 ${verifMeta.boxClass}`}>
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <div className={`flex items-center space-x-2 font-semibold ${verifMeta.textClass}`}>
              {verification.is_verified ? (
                <ShieldCheck className="w-4 h-4 shrink-0" />
              ) : (
                <ShieldAlert className="w-4 h-4 shrink-0" />
              )}
              <span>{verifMeta.headline}</span>
            </div>
            <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono text-slate-300">
              <span>
                Verification Status: <strong>{verifMeta.label}</strong>
              </span>
              {typeof verification.analytical_verification === 'boolean' && (
                <span className="px-2 py-0.5 rounded bg-slate-950/60 border border-slate-700/80">
                  Analytical: {verification.analytical_verification ? 'PASSED' : 'FALSE'}
                </span>
              )}
            </div>
          </div>

          {verification.unsupported_claims && verification.unsupported_claims.length > 0 && (
            <div className="text-amber-200 text-[11px]">
              <strong>Flagged / Unsupported Claims Removed:</strong>{' '}
              {verification.unsupported_claims.join('; ')}
            </div>
          )}

          {verification.missing_evidence && verification.missing_evidence.length > 0 && (
            <div className="text-slate-300 text-[11px]">
              <strong>Missing Evidence:</strong> {verification.missing_evidence.join('; ')}
            </div>
          )}

          {verification.disclosed_limitations && verification.disclosed_limitations.length > 0 && (
            <ul className="list-disc pl-4 space-y-0.5 text-[11px] text-slate-300">
              {verification.disclosed_limitations.map((lim, i) => (
                <li key={i}>{lim}</li>
              ))}
            </ul>
          )}
        </div>
      ) : (
        <div className="p-3.5 rounded-xl border border-slate-700/80 bg-slate-900/60 text-xs text-slate-300 flex items-center justify-between gap-2">
          <div>
            <strong>Legacy Audit Record:</strong> Detailed verification diagnostics were not persisted for this
            historical record.
          </div>
          <span
            className={`font-mono text-[11px] font-semibold px-2 py-0.5 rounded ${
              verificationPassed ? 'bg-emerald-500/15 text-emerald-300' : 'bg-amber-500/15 text-amber-300'
            }`}
          >
            {verificationPassed ? 'VERIFIED (Flag)' : 'UNVERIFIED (Flag)'}
          </span>
        </div>
      )}

      {/* Provenance & Provider Mode Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-[11px] font-mono bg-slate-950/60 border border-slate-800 rounded-xl p-3 text-slate-300">
        <div>
          <span className="text-slate-400 block">Input Provenance</span>
          <strong className="text-white">{dataSource ?? 'Unavailable (Legacy)'}</strong>
        </div>
        <div>
          <span className="text-slate-400 block">Model Training Provenance</span>
          <strong className="text-white">{trainingDataSource ?? 'Unavailable (Legacy)'}</strong>
        </div>
        <div>
          <span className="text-slate-400 block">Personalization Scope</span>
          <strong className="text-white">{personalizationScope ?? 'Unavailable (Legacy)'}</strong>
        </div>
        {(providerMode || typeof fallbackUsed === 'boolean') && (
          <div className="sm:col-span-3 pt-2 border-t border-slate-800/80 flex flex-wrap items-center justify-between gap-2 text-[11px]">
            <span>
              Runtime Mode: <strong className="text-slate-200">{providerMode || 'N/A'}</strong>
            </span>
            {typeof fallbackUsed === 'boolean' && (
              <span className={fallbackUsed ? 'text-amber-300 font-semibold' : 'text-slate-400'}>
                Fallback Triggered: {fallbackUsed ? 'Yes (Deterministic Fallback)' : 'No'}
              </span>
            )}
          </div>
        )}
      </div>

      {/* Findings & Tools Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div>
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 mb-3 flex items-center gap-1.5">
            <CheckCircle2 className="w-4 h-4 text-indigo-400" />
            <span>
              Structured Findings ({Array.isArray(findings) ? findings.length : findingsCount})
            </span>
          </h4>
          {Array.isArray(findings) ? (
            findings.length === 0 ? (
              <div className="p-4 rounded-xl border border-dashed border-slate-800 text-xs text-slate-400">
                No empirical findings emitted for this execution.
              </div>
            ) : (
              <div className="space-y-2">
                {findings.map((f, i) => (
                  <div
                    key={i}
                    className="p-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 text-xs text-slate-700 dark:text-slate-300 leading-relaxed"
                  >
                    {typeof f === 'string' ? f : JSON.stringify(f)}
                  </div>
                ))}
              </div>
            )
          ) : (
            <div className="p-4 rounded-xl border border-dashed border-slate-700 bg-slate-950/40 text-xs text-slate-400">
              Structured findings snapshot unavailable for legacy execution record (recorded count:{' '}
              <strong className="text-slate-200">{findingsCount}</strong>).
            </div>
          )}
        </div>

        <div>
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 mb-3 flex items-center gap-1.5">
            <Terminal className="w-4 h-4 text-indigo-400" />
            <span>Tools Trace ({tools.length})</span>
          </h4>
          {tools.length === 0 ? (
            <div className="p-4 rounded-xl border border-dashed border-slate-800 text-xs text-slate-400">
              No tool invocations recorded for this run.
            </div>
          ) : (
            <div className="space-y-2">
              {tools.map((t, i) => {
                const colors = toolStatusColor(t.status, t.executed);
                return (
                  <div
                    key={i}
                    className="p-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 text-xs font-mono space-y-1.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center space-x-2 min-w-0">
                        <span className={`w-2 h-2 rounded-full shrink-0 ${colors.dot}`} />
                        <span className="font-semibold text-slate-800 dark:text-slate-200 truncate">
                          {t.toolName}
                        </span>
                        {!t.executed && (
                          <span className="text-[10px] text-rose-400">(Not Executed)</span>
                        )}
                      </div>
                      <div className="flex items-center space-x-3 text-[11px] text-slate-400 shrink-0">
                        {t.dataSource && <span>{t.dataSource}</span>}
                        <span>{t.durationMs !== null ? `${t.durationMs.toFixed(0)} ms` : '—'}</span>
                        <span className={`${colors.text} font-semibold`}>{t.status}</span>
                      </div>
                    </div>
                    {(t.trainingDataSource || t.personalizationScope) && (
                      <div className="text-[10px] text-slate-400 flex flex-wrap gap-x-3 gap-y-0.5 pl-4">
                        {t.trainingDataSource && <span>Train: {t.trainingDataSource}</span>}
                        {t.personalizationScope && <span>Scope: {t.personalizationScope}</span>}
                      </div>
                    )}
                    {t.errorMessage && (
                      <div className="text-[11px] text-rose-300 pl-4">{t.errorMessage}</div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Recommendations & Supporting Evidence */}
      {(Array.isArray(recommendations) && recommendations.length > 0) ||
      (recommendations == null && recommendationsCount > 0) ? (
        <div className="space-y-3">
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 flex items-center gap-1.5">
            <Lightbulb className="w-4 h-4 text-amber-400" />
            <span>
              Recommendations &amp; Supporting Evidence (
              {Array.isArray(recommendations) ? recommendations.length : recommendationsCount})
            </span>
          </h4>
          {Array.isArray(recommendations) ? (
            <div className="space-y-2.5">
              {recommendations.map((rec, idx) => {
                const evidence =
                  (rec.observed_evidence as Record<string, unknown> | undefined) ||
                  (rec.evidence as Record<string, unknown> | undefined);
                const actionText =
                  (typeof rec.proposed_action === 'string' && rec.proposed_action) ||
                  (typeof rec.action === 'string' && rec.action) ||
                  null;
                const rationaleText =
                  (typeof rec.rationale === 'string' && rec.rationale) ||
                  (typeof rec.explanation === 'string' && rec.explanation) ||
                  null;
                return (
                  <div
                    key={String(rec.recommendation_id || rec.rec_id || idx)}
                    className="p-3.5 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950/50 text-xs space-y-1.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-slate-900 dark:text-white">
                        {rec.title || actionText || `Recommendation ${idx + 1}`}
                      </span>
                      <div className="flex items-center gap-2 font-mono text-[10px] text-slate-400">
                        {rec.category && (
                          <span className="px-2 py-0.5 rounded bg-indigo-500/15 text-indigo-300 uppercase">
                            {rec.category}
                          </span>
                        )}
                        {typeof rec.priority_score === 'number' && (
                          <span>Priority: {rec.priority_score}</span>
                        )}
                      </div>
                    </div>
                    {actionText && rec.title && (
                      <p className="text-slate-300">{actionText}</p>
                    )}
                    {rationaleText && (
                      <p className="text-slate-400 leading-relaxed">{rationaleText}</p>
                    )}
                    {evidence && Object.keys(evidence).length > 0 && (
                      <div className="pt-1.5 flex flex-wrap gap-2 text-[10px] font-mono text-cyan-300">
                        {Object.entries(evidence).map(([k, v]) => (
                          <span
                            key={k}
                            className="px-2 py-0.5 rounded bg-slate-900 border border-slate-800"
                          >
                            {k}: {typeof v === 'object' ? JSON.stringify(v) : String(v)}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="p-4 rounded-xl border border-dashed border-slate-700 bg-slate-950/40 text-xs text-slate-400">
              Detailed recommendations snapshot unavailable for legacy execution record (recorded count:{' '}
              <strong className="text-slate-200">{recommendationsCount}</strong>).
            </div>
          )}
        </div>
      ) : null}

      {/* Simulation Snapshot */}
      {(simulationResult || simulationPerformed) && (
        <div className="space-y-2.5">
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 flex items-center gap-1.5">
            <Sliders className="w-4 h-4 text-purple-400" />
            <span>Counterfactual Simulation Snapshot</span>
          </h4>
          {simulationResult ? (
            (() => {
              const baseScore =
                typeof simulationResult.baseline_prediction === 'number'
                  ? simulationResult.baseline_prediction
                  : typeof simulationResult.baseline_productivity === 'number'
                  ? simulationResult.baseline_productivity
                  : null;
              const simScore =
                typeof simulationResult.simulated_prediction === 'number'
                  ? simulationResult.simulated_prediction
                  : typeof simulationResult.simulated_productivity === 'number'
                  ? simulationResult.simulated_productivity
                  : null;
              const deltaVal =
                typeof simulationResult.prediction_delta === 'number'
                  ? simulationResult.prediction_delta
                  : typeof simulationResult.delta === 'number'
                  ? simulationResult.delta
                  : null;
              const warningsList =
                (Array.isArray(simulationResult.warnings) && simulationResult.warnings.length > 0
                  ? simulationResult.warnings
                  : simulationResult.out_of_distribution_warnings) || [];
              return (
                <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950/60 text-xs space-y-2">
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 font-mono">
                    <div>
                      <span className="text-slate-400 block text-[10px]">Task Mode</span>
                      <strong className="text-white">{simulationResult.task_type ?? 'N/A'}</strong>
                    </div>
                    <div>
                      <span className="text-slate-400 block text-[10px]">Baseline Score</span>
                      <strong className="text-white">
                        {baseScore !== null ? baseScore.toFixed(1) : 'N/A'}
                      </strong>
                    </div>
                    <div>
                      <span className="text-slate-400 block text-[10px]">Simulated Score</span>
                      <strong className="text-cyan-300">
                        {simScore !== null ? simScore.toFixed(1) : 'N/A'}
                      </strong>
                    </div>
                    <div>
                      <span className="text-slate-400 block text-[10px]">Projected Delta</span>
                      <strong
                        className={
                          (deltaVal ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'
                        }
                      >
                        {deltaVal !== null
                          ? `${deltaVal >= 0 ? '+' : ''}${deltaVal.toFixed(2)}`
                          : 'N/A'}
                      </strong>
                    </div>
                  </div>
                  {warningsList.length > 0 && (
                    <div className="text-amber-300 text-[11px]">
                      <strong>OOD Warnings:</strong> {warningsList.join('; ')}
                    </div>
                  )}
                </div>
              );
            })()
          ) : (
            <div className="p-4 rounded-xl border border-dashed border-slate-700 bg-slate-950/40 text-xs text-slate-400">
              Detailed simulation snapshot unavailable for legacy execution record.
            </div>
          )}
        </div>
      )}

      {disclaimer && (
        <p className="text-[11px] text-slate-500 dark:text-slate-400 pt-2 border-t border-slate-800">
          {disclaimer}
        </p>
      )}
    </div>
  );
};
