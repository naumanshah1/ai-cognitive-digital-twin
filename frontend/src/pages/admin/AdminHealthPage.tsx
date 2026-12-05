import React, { useState, useEffect } from 'react';
import {
  RefreshCw,
  Database,
  Cpu,
  Shield,
  Clock,
} from 'lucide-react';
import { api } from '../../services/api';
import type { HealthResponse, ReadinessResponse, AdminSystemDiagnostics } from '../../types/api';
import { ErrorAlert } from '../../components/common/ErrorAlert';

export const AdminHealthPage: React.FC = () => {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [readiness, setReadiness] = useState<ReadinessResponse | null>(null);
  const [diagnostics, setDiagnostics] = useState<AdminSystemDiagnostics | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pingMs, setPingMs] = useState<number | null>(null);
  const [lastChecked, setLastChecked] = useState<Date | null>(null);

  const runDiagnostics = async () => {
    setLoading(true);
    setError(null);
    const start = performance.now();
    try {
      // 1. Check Liveness
      const healthRes = await api.getHealth();
      setHealth(healthRes);
      const elapsed = performance.now() - start;
      setPingMs(elapsed);

      // 2. Check Readiness
      try {
        const readyRes = await api.getReadiness();
        setReadiness(readyRes);
      } catch (rErr: unknown) {
        console.warn('Readiness endpoint unavailable:', rErr);
        setReadiness(null);
      }

      // 3. Check Admin-only System Diagnostics
      try {
        const diagRes = await api.getAdminSystem();
        setDiagnostics(diagRes);
      } catch (dErr: unknown) {
        console.warn('Diagnostics endpoint unavailable:', dErr);
      }

      setLastChecked(new Date());
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Backend diagnostics failed';
      setError(msg);
      setHealth(null);
      setReadiness(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    runDiagnostics();
  }, []);

  const db = readiness?.components?.database;
  const models = readiness?.components?.models || readiness?.components?.ml_pipeline;

  const isHealthyGateway =
    !error &&
    health?.status === 'ok' &&
    (!readiness || readiness.status === 'ready') &&
    (!diagnostics || diagnostics.status === 'healthy');

  const isDegradedGateway =
    !error &&
    health?.status === 'ok' &&
    (diagnostics?.status === 'degraded' || models?.status === 'degraded');

  const gatewayDotClass = isHealthyGateway
    ? 'bg-emerald-500 animate-pulse'
    : isDegradedGateway
    ? 'bg-amber-400'
    : 'bg-rose-500';

  const dbDiagStatus = diagnostics?.database?.status;
  const dbDiagBadgeClass =
    dbDiagStatus === 'ready'
      ? 'bg-emerald-500/20 text-emerald-300'
      : dbDiagStatus === 'unreachable'
      ? 'bg-rose-500/20 text-rose-300'
      : 'bg-slate-800 text-slate-300';

  const engineDiagStatus = diagnostics?.cognitive_engine?.status;
  const engineDiagBadgeClass =
    engineDiagStatus === 'ready'
      ? 'bg-purple-500/20 text-purple-300'
      : engineDiagStatus === 'degraded'
      ? 'bg-amber-500/20 text-amber-300'
      : engineDiagStatus === 'unavailable'
      ? 'bg-rose-500/20 text-rose-300'
      : 'bg-slate-800 text-slate-300';

  const geminiKeyConfigured = diagnostics?.cognitive_engine?.gemini_key_configured;

  return (
    <div className="space-y-6">
      {/* Title */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="inline-flex items-center space-x-1.5 px-2.5 py-0.5 rounded text-[11px] font-semibold bg-amber-500/20 text-amber-300 border border-amber-500/30 mb-2">
            <Shield className="w-3 h-3 text-amber-400" />
            <span>Infrastructure Diagnostics</span>
          </div>
          <h1 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight flex items-center gap-2">
            System Health & Infrastructure
          </h1>
          <p className="text-xs sm:text-sm text-slate-400 mt-1">
            Real-time probes for FastAPI application server, database connection pool, and ML model runtime.
          </p>
        </div>

        <button
          type="button"
          onClick={runDiagnostics}
          disabled={loading}
          className="inline-flex items-center space-x-2 px-3.5 py-2 text-xs font-medium rounded-xl text-slate-200 bg-slate-900 border border-slate-800 hover:bg-slate-800 transition shadow-xs disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 text-amber-400 ${loading ? 'animate-spin' : ''}`} />
          <span>Run Probe Diagnostics</span>
        </button>
      </div>

      {error && (
        <ErrorAlert
          title="Backend Unreachable"
          message={error}
          onRetry={runDiagnostics}
        />
      )}

      {/* Primary Status Banner */}
      <div className="bg-slate-900/90 p-6 rounded-2xl border border-slate-800 shadow-xs">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-4 border-b border-slate-800 gap-3">
          <div className="flex items-center space-x-3">
            <div className={`w-3 h-3 rounded-full ${gatewayDotClass}`} />
            <span className="text-base font-semibold text-white">
              Primary Gateway Status
            </span>
          </div>
          <div className="flex items-center space-x-3 text-xs text-slate-400">
            {lastChecked && (
              <span className="flex items-center">
                <Clock className="w-3.5 h-3.5 mr-1 text-slate-500" />
                Checked: {lastChecked.toLocaleTimeString()}
              </span>
            )}
            {pingMs !== null && (
              <span className="px-2 py-0.5 rounded-full bg-slate-950 font-mono text-[11px] text-slate-300 border border-slate-800">
                Ping: {pingMs.toFixed(1)}ms
              </span>
            )}
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-6 pt-5">
          <div>
            <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider block mb-1">
              API Process Status
            </span>
            <div className="flex items-center space-x-2 mt-1">
              <span
                className={`w-2 h-2 rounded-full ${
                  health?.status === 'ok' ? 'bg-emerald-500' : 'bg-rose-500'
                }`}
              />
              <span className="text-sm font-semibold text-white capitalize">
                {health?.status === 'ok'
                  ? 'Online & Healthy'
                  : loading
                  ? 'Checking...'
                  : 'Unhealthy / Offline'}
              </span>
            </div>
            <p className="text-xs text-slate-500 mt-1">
              Environment: <span className="font-mono text-slate-400">{health?.environment ?? 'N/A'}</span> •{' '}
              {health?.version ? `v${health.version}` : 'vN/A'}
            </p>
          </div>

          <div>
            <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider block mb-1">
              Database Readiness
            </span>
            <div className="flex items-center space-x-2 mt-1">
              <span
                className={`w-2 h-2 rounded-full ${
                  db?.status === 'ready'
                    ? 'bg-emerald-500'
                    : db?.status === 'unreachable'
                    ? 'bg-rose-500'
                    : 'bg-slate-500'
                }`}
              />
              <span className="text-sm font-semibold text-white capitalize">
                {db?.status === 'ready'
                  ? 'Connected'
                  : db?.status === 'unreachable'
                  ? 'Unreachable'
                  : readiness
                  ? 'Unready'
                  : 'Unavailable'}
              </span>
            </div>
            <p className="text-xs text-slate-500 mt-1">
              Latency:{' '}
              <span className="font-mono text-slate-400">
                {typeof db?.latency_ms === 'number' ? `${db.latency_ms.toFixed(1)}ms` : 'N/A'}
              </span>
            </p>
          </div>

          <div>
            <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider block mb-1">
              Cognitive Models
            </span>
            <div className="flex items-center space-x-2 mt-1">
              <span
                className={`w-2 h-2 rounded-full ${
                  models?.status === 'ready'
                    ? 'bg-emerald-500'
                    : models?.status === 'standby'
                    ? 'bg-cyan-400'
                    : models?.status === 'degraded'
                    ? 'bg-amber-400'
                    : models?.status === 'unavailable'
                    ? 'bg-rose-500'
                    : 'bg-slate-500'
                }`}
              />
              <span className="text-sm font-semibold text-white capitalize">
                {models?.status === 'ready'
                  ? 'Pipeline Ready'
                  : models?.status === 'standby'
                  ? 'Standby (Lazy Init)'
                  : models?.status === 'degraded'
                  ? 'Degraded'
                  : models?.status === 'unavailable'
                  ? 'Unavailable'
                  : 'Unknown'}
              </span>
            </div>
            <p className="text-xs text-slate-500 mt-1">
              LangGraph + ML runtime
            </p>
          </div>
        </div>
      </div>

      {/* Deep Component Breakdown */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* Database Diagnostic Details */}
        <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-6 shadow-xs">
          <div className="flex items-center justify-between pb-4 border-b border-slate-800 mb-4">
            <div className="flex items-center space-x-2.5">
              <Database className="w-5 h-5 text-emerald-400" />
              <h3 className="text-sm font-bold text-white">Database Connection Pool</h3>
            </div>
            <span className={`text-[11px] px-2 py-0.5 rounded font-semibold uppercase ${dbDiagBadgeClass}`}>
              {dbDiagStatus ?? 'Unknown'}
            </span>
          </div>

          <div className="space-y-3 text-xs">
            <div className="flex justify-between py-1.5 border-b border-slate-800/60">
              <span className="text-slate-400">Dialect & Driver:</span>
              <span className="font-mono text-slate-200">
                {diagnostics?.database?.dialect ?? 'N/A'}
              </span>
            </div>
            <div className="flex justify-between py-1.5 border-b border-slate-800/60">
              <span className="text-slate-400">Target Database:</span>
              <span className="font-mono text-slate-200">
                {diagnostics?.database?.database_name ?? 'N/A'}
              </span>
            </div>
            <div className="flex justify-between py-1.5 border-b border-slate-800/60">
              <span className="text-slate-400">Pool Max Size / Overflow:</span>
              <span className="font-mono text-slate-200">
                {diagnostics?.database?.pool_size != null
                  ? `${diagnostics.database.pool_size} (overflow: ${diagnostics.database.overflow ?? diagnostics.database.max_overflow ?? 0})`
                  : 'N/A'}
              </span>
            </div>
            <div className="flex justify-between py-1.5">
              <span className="text-slate-400">Checked In / Active:</span>
              <span className="font-mono text-slate-200">
                {diagnostics?.database?.checked_in != null && diagnostics?.database?.checked_out != null
                  ? `${diagnostics.database.checked_in} / ${diagnostics.database.checked_out}`
                  : 'N/A'}
              </span>
            </div>
          </div>
        </div>

        {/* Cognitive Engine Details */}
        <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-6 shadow-xs">
          <div className="flex items-center justify-between pb-4 border-b border-slate-800 mb-4">
            <div className="flex items-center space-x-2.5">
              <Cpu className="w-5 h-5 text-purple-400" />
              <h3 className="text-sm font-bold text-white">Cognitive Agent Engine</h3>
            </div>
            <span className={`text-[11px] px-2 py-0.5 rounded font-semibold uppercase ${engineDiagBadgeClass}`}>
              {engineDiagStatus ?? 'Unknown'}
            </span>
          </div>

          <div className="space-y-3 text-xs">
            <div className="flex justify-between py-1.5 border-b border-slate-800/60">
              <span className="text-slate-400">Default Execution Mode:</span>
              <span className="font-mono text-slate-200">
                {diagnostics?.cognitive_engine?.default_mode ?? 'N/A'}
              </span>
            </div>
            <div className="flex justify-between py-1.5 border-b border-slate-800/60">
              <span className="text-slate-400">Gemini Model Configured:</span>
              <span className="font-mono text-slate-200">
                {diagnostics?.cognitive_engine?.gemini_model_name ?? 'N/A'}
              </span>
            </div>
            <div className="flex justify-between py-1.5 border-b border-slate-800/60">
              <span className="text-slate-400">API Key Configured:</span>
              <span
                className={`font-semibold ${
                  geminiKeyConfigured === true
                    ? 'text-emerald-400'
                    : geminiKeyConfigured === false
                    ? 'text-amber-400'
                    : 'text-slate-400'
                }`}
              >
                {geminiKeyConfigured === true
                  ? 'Yes (Server-Side)'
                  : geminiKeyConfigured === false
                  ? 'No (Not Configured)'
                  : 'Unknown'}
              </span>
            </div>
            <div className="flex justify-between py-1.5">
              <span className="text-slate-400">Runtime Estimators:</span>
              <span className="text-slate-200">
                {diagnostics?.cognitive_engine?.models_initialized === true
                  ? 'Initialized'
                  : diagnostics?.cognitive_engine?.models_initialized === false
                  ? 'Standby (Lazy Init)'
                  : 'Unknown'}
              </span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
