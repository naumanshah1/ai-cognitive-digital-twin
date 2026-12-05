import React, { useState, useMemo, useEffect, useCallback } from 'react';
import {
  Sliders,
  Send,
  ShieldAlert,
  Layers,
  TrendingUp,
  TrendingDown,
  RotateCcw,
  Zap,
  HelpCircle,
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
  Cell,
  ReferenceLine,
} from 'recharts';
import { useAuth } from '../context/AuthContext';
import { useDemo } from '../context/DemoContext';
import { apiClient, ApiClientError } from '../services/api';
import type {
  TelemetrySimulationBaselineResponse,
  TelemetrySimulationResponse,
} from '../types/api';
import { LoadingSpinner } from '../components/common/LoadingSpinner';
import { ErrorAlert } from '../components/common/ErrorAlert';
import { EmptyState } from '../components/common/EmptyState';

const formatScore = (val: number | null | undefined, digits: number = 1): string => {
  if (val === null || val === undefined || !Number.isFinite(val)) return 'N/A';
  return val.toFixed(digits);
};

const formatFeatureLabel = (key: string): string => {
  switch (key) {
    case 'focus_duration_hours':
      return 'Daily Focus Hours';
    case 'work_session_duration_hours':
      return 'Work Session Hours';
    case 'sleep_hours':
      return 'Nocturnal Sleep Hours';
    case 'screen_time_hours':
      return 'Total Screen Hours';
    case 'interruption_count':
      return 'Daily Interruptions';
    case 'work_session_utilization':
      return 'Work Session Utilization (Coupled)';
    case 'task_completion_rate':
      return 'Task Completion Rate (Coupled)';
    case 'inactivity_ratio':
      return 'Inactivity Ratio (Coupled)';
    default:
      return key.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
  }
};

export const SimulationPage: React.FC = () => {
  const { user, loadingUser } = useAuth();
  const { isExplicitDemo, activePersona, setDemoMode } = useDemo();

  const demoBaseline = activePersona.simulationBaseline;

  // Backend baseline & simulation responses (live mode)
  const [baselineLoading, setBaselineLoading] = useState<boolean>(true);
  const [baselineError, setBaselineError] = useState<string | null>(null);
  const [baselineResp, setBaselineResp] = useState<TelemetrySimulationBaselineResponse | null>(null);

  // Controls (initialized to persisted live observation or explicit demo fixture)
  const [taskType, setTaskType] = useState<'retrospective' | 'forecasting'>('retrospective');
  const [focusHours, setFocusHours] = useState<number>(4.0);
  const [workSessionHours, setWorkSessionHours] = useState<number>(7.0);
  const [sleepHours, setSleepHours] = useState<number>(7.5);
  const [screenHours, setScreenHours] = useState<number>(7.0);
  const [interruptions, setInterruptions] = useState<number>(2);

  const [simLoading, setSimLoading] = useState<boolean>(false);
  const [simError, setSimError] = useState<string | null>(null);
  const [simResult, setSimResult] = useState<TelemetrySimulationResponse | null>(null);

  const applyBaselineToControls = useCallback(
    (resp: TelemetrySimulationBaselineResponse | null) => {
      if (isExplicitDemo) {
        setFocusHours(demoBaseline.focusHours);
        setWorkSessionHours(Math.max(demoBaseline.focusHours + 1.5, 7.0));
        setSleepHours(demoBaseline.sleepHours);
        setScreenHours(demoBaseline.screenHours);
        setInterruptions(demoBaseline.interruptions);
        return;
      }
      if (resp?.baseline_inputs) {
        setFocusHours(resp.baseline_inputs.focus_duration_hours);
        setWorkSessionHours(resp.baseline_inputs.work_session_duration_hours);
        setSleepHours(resp.baseline_inputs.sleep_hours);
        setScreenHours(resp.baseline_inputs.screen_time_hours);
        setInterruptions(resp.baseline_inputs.interruption_count);
      }
    },
    [isExplicitDemo, demoBaseline],
  );

  const loadBaseline = useCallback(async () => {
    if (loadingUser) return;

    if (isExplicitDemo) {
      setBaselineError(null);
      setSimError(null);
      setSimResult(null);
      setBaselineLoading(false);
      applyBaselineToControls(null);
      return;
    }

    if (!user) {
      setBaselineResp(null);
      setBaselineError('Authenticated user session is required to load personal simulation baseline.');
      setBaselineLoading(false);
      return;
    }

    setBaselineLoading(true);
    setBaselineError(null);
    setSimError(null);
    setSimResult(null);

    try {
      const resp = await apiClient.getSimulationBaseline();
      setBaselineResp(resp);
      applyBaselineToControls(resp);
    } catch (err: unknown) {
      const msg =
        err instanceof ApiClientError
          ? err.message
          : err instanceof Error
          ? err.message
          : 'Unable to load persisted simulation baseline.';
      setBaselineResp(null);
      setBaselineError(msg);
    } finally {
      setBaselineLoading(false);
    }
  }, [loadingUser, isExplicitDemo, user, applyBaselineToControls]);

  useEffect(() => {
    void loadBaseline();
  }, [user?.id, isExplicitDemo, loadBaseline]);

  // Reference baseline values depending on live vs explicit demo
  const baseFocus = isExplicitDemo
    ? demoBaseline.focusHours
    : baselineResp?.baseline_inputs?.focus_duration_hours ?? 0;
  const baseSession = isExplicitDemo
    ? Math.max(demoBaseline.focusHours + 1.5, 7.0)
    : baselineResp?.baseline_inputs?.work_session_duration_hours ?? 0;
  const baseSleep = isExplicitDemo
    ? demoBaseline.sleepHours
    : baselineResp?.baseline_inputs?.sleep_hours ?? 0;
  const baseScreen = isExplicitDemo
    ? demoBaseline.screenHours
    : baselineResp?.baseline_inputs?.screen_time_hours ?? 0;
  const baseInterr = isExplicitDemo
    ? demoBaseline.interruptions
    : baselineResp?.baseline_inputs?.interruption_count ?? 0;

  const isControlsDirty = useMemo(() => {
    return (
      Math.abs(focusHours - baseFocus) > 1e-4 ||
      Math.abs(workSessionHours - baseSession) > 1e-4 ||
      Math.abs(sleepHours - baseSleep) > 1e-4 ||
      Math.abs(screenHours - baseScreen) > 1e-4 ||
      interruptions !== baseInterr
    );
  }, [focusHours, workSessionHours, sleepHours, screenHours, interruptions, baseFocus, baseSession, baseSleep, baseScreen, baseInterr]);

  const applyPreset = (presetName: string) => {
    setSimResult(null);
    setSimError(null);
    switch (presetName) {
      case 'DEEP_WORK': {
        const nextFocus = Number(Math.min(12.0, baseFocus + 2.0).toFixed(1));
        setFocusHours(nextFocus);
        setWorkSessionHours(Number(Math.min(16.0, Math.max(baseSession, nextFocus + 0.5)).toFixed(1)));
        setInterruptions(Math.max(0, baseInterr - 2));
        break;
      }
      case 'MEETING_RECOVERY':
        setScreenHours(Number(Math.max(1.0, baseScreen - 1.5).toFixed(1)));
        setSleepHours(Number(Math.min(12.0, baseSleep + 1.0).toFixed(1)));
        break;
      case 'SLEEP_OPTIMIZATION':
        setSleepHours(Number(Math.min(12.0, baseSleep + 1.5).toFixed(1)));
        break;
      case 'FRAGMENTATION_TEST':
        setFocusHours(Number(Math.max(0.5, baseFocus - 1.5).toFixed(1)));
        setInterruptions(Math.min(50, baseInterr + 4));
        break;
      case 'RESET':
        setFocusHours(baseFocus);
        setWorkSessionHours(baseSession);
        setSleepHours(baseSleep);
        setScreenHours(baseScreen);
        setInterruptions(baseInterr);
        break;
      default:
        break;
    }
  };

  const handleRunSimulation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isExplicitDemo) {
      // Explicit Demo mode runs illustrative client fixture preview without hitting real user telemetry endpoints
      setSimError(null);
      return;
    }

    setSimLoading(true);
    setSimError(null);

    try {
      const res = await apiClient.runSimulation({
        task_type: taskType,
        parameter_mode: 'absolute',
        modifications: {
          focus_duration_hours: focusHours,
          work_session_duration_hours: workSessionHours,
          sleep_hours: sleepHours,
          screen_time_hours: screenHours,
          interruption_count: interruptions,
        },
      });
      setSimResult(res);
    } catch (err: unknown) {
      const msg =
        err instanceof ApiClientError
          ? err.message
          : err instanceof Error
          ? err.message
          : 'Simulation execution failed';
      setSimError(msg);
    } finally {
      setSimLoading(false);
    }
  };

  // Demo-only illustrative numbers (never active in live mode)
  const demoSimulatedScore = useMemo(() => {
    if (!isExplicitDemo) return null;
    const dFocus = focusHours - baseFocus;
    const dSleep = sleepHours - baseSleep;
    const dScreen = screenHours - baseScreen;
    const dInter = interruptions - baseInterr;
    const delta = dFocus * 3.2 + dSleep * 2.1 - dScreen * 1.1 - dInter * 2.4;
    return Number(Math.max(25, Math.min(98, demoBaseline.baselineProductivity + delta)).toFixed(1));
  }, [isExplicitDemo, focusHours, sleepHours, screenHours, interruptions, baseFocus, baseSleep, baseScreen, baseInterr, demoBaseline.baselineProductivity]);

  // Server-backed predictions for live mode
  const liveBaselinePrediction = useMemo<number | null>(() => {
    if (isExplicitDemo) return demoBaseline.baselineProductivity;
    if (simResult && !simResult.insufficient_data && typeof simResult.baseline_prediction === 'number') {
      return simResult.baseline_prediction;
    }
    if (!baselineResp) return null;
    return taskType === 'forecasting'
      ? baselineResp.forecasting_baseline_prediction ?? null
      : baselineResp.retrospective_baseline_prediction ?? null;
  }, [isExplicitDemo, demoBaseline.baselineProductivity, simResult, baselineResp, taskType]);

  const liveSimulatedPrediction = useMemo<number | null>(() => {
    if (isExplicitDemo) return demoSimulatedScore;
    if (simResult) {
      if (simResult.insufficient_data) return null;
      return simResult.simulated_prediction ?? null;
    }
    if (!isControlsDirty) return liveBaselinePrediction;
    return null;
  }, [isExplicitDemo, demoSimulatedScore, simResult, isControlsDirty, liveBaselinePrediction]);

  const liveDelta = useMemo<number | null>(() => {
    if (isExplicitDemo && demoSimulatedScore !== null) {
      return Number((demoSimulatedScore - demoBaseline.baselineProductivity).toFixed(1));
    }
    if (simResult && !simResult.insufficient_data && typeof simResult.prediction_delta === 'number') {
      return simResult.prediction_delta;
    }
    if (!isControlsDirty && liveBaselinePrediction !== null) return 0.0;
    return null;
  }, [isExplicitDemo, demoSimulatedScore, demoBaseline.baselineProductivity, simResult, isControlsDirty, liveBaselinePrediction]);

  const divergingData = useMemo(() => {
    const items = [
      { name: 'Focus (h)', delta: Number((focusHours - baseFocus).toFixed(2)) },
      { name: 'Session (h)', delta: Number((workSessionHours - baseSession).toFixed(2)) },
      { name: 'Sleep (h)', delta: Number((sleepHours - baseSleep).toFixed(2)) },
      { name: 'Screen (h)', delta: Number((screenHours - baseScreen).toFixed(2)) },
      { name: 'Interruptions', delta: -(interruptions - baseInterr) },
    ];
    if (liveDelta !== null) {
      items.push({ name: 'Predicted Pts', delta: Number(liveDelta.toFixed(2)) });
    }
    return items;
  }, [focusHours, workSessionHours, sleepHours, screenHours, interruptions, baseFocus, baseSession, baseSleep, baseScreen, baseInterr, liveDelta]);

  const showOodWarning = isExplicitDemo
    ? focusHours > 8.0 || focusHours < 2.5 || sleepHours < 5.0 || interruptions > 8
    : Boolean(simResult?.is_out_of_distribution);

  if (!isExplicitDemo && (loadingUser || (baselineLoading && !baselineResp && !baselineError))) {
    return <LoadingSpinner message="Loading personal simulation baseline..." fullHeight />;
  }

  const liveHasData = Boolean(baselineResp?.has_data && baselineResp?.baseline_inputs);
  const activeDataSource = isExplicitDemo
    ? 'synthetic_demo_telemetry'
    : simResult?.data_source || baselineResp?.data_source || 'unknown';
  const activeTrainingSource = isExplicitDemo
    ? 'synthetic_demo_telemetry'
    : simResult?.training_data_source || baselineResp?.training_data_source || 'not_applicable';
  const activeScope = isExplicitDemo
    ? 'synthetic_demo_preview'
    : simResult?.personalization_scope || baselineResp?.personalization_scope || 'unknown';

  return (
    <div className="space-y-8">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="inline-flex items-center space-x-2 px-3 py-1 rounded-full text-xs font-semibold bg-indigo-500/10 text-indigo-400 border border-indigo-500/20 mb-2">
            <Sliders className="w-3.5 h-3.5" />
            <span>
              {isExplicitDemo
                ? `Synthetic Demo Preview · ${activePersona.name}`
                : liveHasData
                ? `Counterfactual Scenario Engine · ${activeDataSource}`
                : 'Counterfactual Scenario Engine · Awaiting Telemetry'}
            </span>
          </div>
          <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-slate-900 dark:text-white">
            What-if Simulation Engine
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1 max-w-3xl">
            Explore hypothetical parameter adjustments anchored to your latest persisted daily observation using global
            pre-trained regression and temporal forecasting models.
          </p>
        </div>

        {/* Data Source Context & Explicit Demo Toggle */}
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
                {isExplicitDemo
                  ? `Synthetic Baseline: ${demoBaseline.baselineProductivity.toFixed(1)} Pts`
                  : baselineResp?.origin_date
                  ? `Origin: ${baselineResp.origin_date} · Hypothetical Only (Not Persisted)`
                  : 'No persisted baseline'}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Live Baseline Error */}
      {!isExplicitDemo && baselineError && (
        <ErrorAlert
          title="Unable to Load Simulation Baseline"
          message={baselineError}
          onRetry={() => void loadBaseline()}
        />
      )}

      {/* Live Empty Telemetry State */}
      {!isExplicitDemo && !baselineError && baselineResp && !liveHasData && (
        <EmptyState
          title="No Persisted Behavioural Telemetry"
          description={
            baselineResp.limitations ||
            'At least one persisted daily observation is required before running counterfactual simulations.'
          }
          action={{
            label: 'Refresh Baseline',
            onClick: () => void loadBaseline(),
          }}
        />
      )}

      {/* Simulation Errors (validation / logical conflict / API error) */}
      {!isExplicitDemo && simError && (
        <ErrorAlert title="Simulation Notice" message={simError} />
      )}

      {/* Main Interactive Workspace (Explicit Demo OR Valid Real Telemetry) */}
      {(isExplicitDemo || liveHasData) && (
        <>
          {isExplicitDemo && (
            <div className="rounded-xl bg-cyan-500/10 border border-cyan-500/30 p-4 text-xs text-cyan-200">
              <strong className="uppercase tracking-wider mr-2">Synthetic Demo Mode:</strong>
              Sliders and predictions reflect illustrative synthetic fixture{' '}
              <strong>{activePersona.name}</strong> (synthetic_demo_telemetry), not live account observations.
            </div>
          )}

          {/* Insufficient Data Notice for Forecasting when user has <7 consecutive days */}
          {!isExplicitDemo && taskType === 'forecasting' && baselineResp && !baselineResp.forecasting_eligible && (
            <div className="rounded-xl bg-amber-950/20 border border-amber-500/30 p-4 text-xs text-amber-200 flex items-start gap-3">
              <Info className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
              <div>
                <div className="font-bold text-white mb-0.5">
                  Prospective LSTM Forecasting Requires 7 Consecutive Daily Records
                </div>
                <p className="text-slate-300">
                  {baselineResp.forecasting_reason ||
                    'Insufficient continuous daily observations for sequence forecasting. Switch to Retrospective Counterfactual or ingest consecutive daily observations.'}
                </p>
              </div>
            </div>
          )}

          {/* Backend Simulation Insufficient Data Response */}
          {!isExplicitDemo && simResult?.insufficient_data && (
            <div className="rounded-xl bg-amber-950/20 border border-amber-500/30 p-4 text-xs text-amber-200 flex items-start gap-3">
              <Info className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
              <div>
                <div className="font-bold text-white mb-0.5">Insufficient Historical Telemetry</div>
                <p className="text-slate-300">{simResult.error || simResult.limitations}</p>
              </div>
            </div>
          )}

          {/* Out-of-distribution warnings */}
          {showOodWarning && (
            <div className="rounded-xl bg-amber-500/10 border border-amber-500/30 p-4 text-amber-300 text-xs flex items-start space-x-3">
              <ShieldAlert className="w-5 h-5 shrink-0 text-amber-400 mt-0.5" />
              <div className="space-y-1">
                <div>
                  <strong>Out-of-Distribution Extrapolation Warning:</strong> One or more parameters fall outside training
                  IQR bounds. Model extrapolations carry higher uncertainty.
                </div>
                {simResult?.warnings && simResult.warnings.length > 0 && (
                  <ul className="list-disc pl-4 space-y-0.5 text-[11px]">
                    {simResult.warnings.map((w, idx) => (
                      <li key={idx}>{w}</li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          )}

          {/* Main Interactive Grid */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-8">
            {/* Controls Column (5 cols) */}
            <div className="lg:col-span-5 space-y-6">
              {/* Presets */}
              <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-5 shadow-xs">
                <div className="text-xs font-semibold text-slate-700 dark:text-slate-300 mb-3 flex items-center justify-between">
                  <span className="flex items-center gap-1.5">
                    <Zap className="w-4 h-4 text-amber-400" />
                    Hypothetical Presets
                  </span>
                  <button
                    type="button"
                    onClick={() => applyPreset('RESET')}
                    className="text-[11px] text-slate-400 hover:text-indigo-400 flex items-center gap-1"
                  >
                    <RotateCcw className="w-3 h-3" />
                    Reset Baseline
                  </button>
                </div>

                <div className="grid grid-cols-2 gap-2 text-xs">
                  <button
                    type="button"
                    onClick={() => applyPreset('DEEP_WORK')}
                    className="p-2.5 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800 hover:border-indigo-500 text-left transition"
                  >
                    <div className="font-semibold text-slate-900 dark:text-white">Protect Focus Time</div>
                    <div className="text-[10px] text-slate-400 mt-0.5">+2.0h focus, -2 interr.</div>
                  </button>

                  <button
                    type="button"
                    onClick={() => applyPreset('MEETING_RECOVERY')}
                    className="p-2.5 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800 hover:border-indigo-500 text-left transition"
                  >
                    <div className="font-semibold text-slate-900 dark:text-white">Reduce Screen Load</div>
                    <div className="text-[10px] text-slate-400 mt-0.5">-1.5h screen, +1.0h sleep</div>
                  </button>

                  <button
                    type="button"
                    onClick={() => applyPreset('SLEEP_OPTIMIZATION')}
                    className="p-2.5 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800 hover:border-indigo-500 text-left transition"
                  >
                    <div className="font-semibold text-slate-900 dark:text-white">Rest &amp; Recovery</div>
                    <div className="text-[10px] text-slate-400 mt-0.5">+1.5h nightly sleep</div>
                  </button>

                  <button
                    type="button"
                    onClick={() => applyPreset('FRAGMENTATION_TEST')}
                    className="p-2.5 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800 hover:border-rose-500 text-left transition"
                  >
                    <div className="font-semibold text-slate-900 dark:text-white">High Interruption Stress</div>
                    <div className="text-[10px] text-slate-400 mt-0.5">+4 interruptions, -1.5h</div>
                  </button>
                </div>
              </div>

              {/* Interactive Sliders Form */}
              <form
                onSubmit={handleRunSimulation}
                className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs space-y-5"
              >
                <div>
                  <h3 className="text-sm font-bold text-slate-900 dark:text-white">
                    Target Parameter Controls (Absolute Values)
                  </h3>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                    Sliders specify hypothetical target daily values evaluated without saving or mutating records.
                  </p>
                </div>

                {/* Focus Duration */}
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-xs">
                    <label htmlFor="sim-focus" className="font-medium text-slate-700 dark:text-slate-300">
                      Daily Focus Time
                    </label>
                    <span className="font-mono font-bold text-indigo-400">
                      {focusHours.toFixed(1)} hrs{' '}
                      <span className="text-[10px] text-slate-400 font-normal">(Base: {baseFocus.toFixed(1)})</span>
                    </span>
                  </div>
                  <input
                    id="sim-focus"
                    type="range"
                    min={0.5}
                    max={14.0}
                    step={0.5}
                    value={focusHours}
                    onChange={(e) => {
                      setFocusHours(parseFloat(e.target.value));
                      setSimResult(null);
                      setSimError(null);
                    }}
                    className="w-full accent-indigo-600 cursor-pointer"
                  />
                </div>

                {/* Work Session Duration */}
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-xs">
                    <label htmlFor="sim-session" className="font-medium text-slate-700 dark:text-slate-300">
                      Work Session Duration
                    </label>
                    <span className="font-mono font-bold text-emerald-400">
                      {workSessionHours.toFixed(1)} hrs{' '}
                      <span className="text-[10px] text-slate-400 font-normal">(Base: {baseSession.toFixed(1)})</span>
                    </span>
                  </div>
                  <input
                    id="sim-session"
                    type="range"
                    min={1.0}
                    max={16.0}
                    step={0.5}
                    value={workSessionHours}
                    onChange={(e) => {
                      setWorkSessionHours(parseFloat(e.target.value));
                      setSimResult(null);
                      setSimError(null);
                    }}
                    className="w-full accent-emerald-500 cursor-pointer"
                  />
                </div>

                {/* Sleep Duration */}
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-xs">
                    <label htmlFor="sim-sleep" className="font-medium text-slate-700 dark:text-slate-300">
                      Nightly Sleep Duration
                    </label>
                    <span className="font-mono font-bold text-cyan-400">
                      {sleepHours.toFixed(1)} hrs{' '}
                      <span className="text-[10px] text-slate-400 font-normal">(Base: {baseSleep.toFixed(1)})</span>
                    </span>
                  </div>
                  <input
                    id="sim-sleep"
                    type="range"
                    min={3.0}
                    max={12.0}
                    step={0.5}
                    value={sleepHours}
                    onChange={(e) => {
                      setSleepHours(parseFloat(e.target.value));
                      setSimResult(null);
                      setSimError(null);
                    }}
                    className="w-full accent-cyan-500 cursor-pointer"
                  />
                </div>

                {/* Screen Time */}
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-xs">
                    <label htmlFor="sim-screen" className="font-medium text-slate-700 dark:text-slate-300">
                      Daily Screen Time
                    </label>
                    <span className="font-mono font-bold text-purple-400">
                      {screenHours.toFixed(1)} hrs{' '}
                      <span className="text-[10px] text-slate-400 font-normal">(Base: {baseScreen.toFixed(1)})</span>
                    </span>
                  </div>
                  <input
                    id="sim-screen"
                    type="range"
                    min={1.0}
                    max={16.0}
                    step={0.5}
                    value={screenHours}
                    onChange={(e) => {
                      setScreenHours(parseFloat(e.target.value));
                      setSimResult(null);
                      setSimError(null);
                    }}
                    className="w-full accent-purple-500 cursor-pointer"
                  />
                </div>

                {/* Interruptions */}
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-xs">
                    <label htmlFor="sim-interruptions" className="font-medium text-slate-700 dark:text-slate-300">
                      Daily Context Switches
                    </label>
                    <span className="font-mono font-bold text-amber-400">
                      {interruptions} events{' '}
                      <span className="text-[10px] text-slate-400 font-normal">(Base: {baseInterr})</span>
                    </span>
                  </div>
                  <input
                    id="sim-interruptions"
                    type="range"
                    min={0}
                    max={25}
                    step={1}
                    value={interruptions}
                    onChange={(e) => {
                      setInterruptions(parseInt(e.target.value, 10));
                      setSimResult(null);
                      setSimError(null);
                    }}
                    className="w-full accent-amber-500 cursor-pointer"
                  />
                </div>

                {/* Estimation Paradigm */}
                <div className="pt-2 border-t border-slate-100 dark:border-slate-800">
                  <label htmlFor="sim-paradigm" className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1.5">
                    Estimation Paradigm
                  </label>
                  <select
                    id="sim-paradigm"
                    value={taskType}
                    onChange={(e) => {
                      setTaskType(e.target.value as 'retrospective' | 'forecasting');
                      setSimResult(null);
                      setSimError(null);
                    }}
                    className="w-full px-3 py-2 text-xs rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                  >
                    <option value="retrospective">Retrospective Counterfactual (Linear Regression)</option>
                    <option value="forecasting">Next-Day Prospective (LSTM Sequence Forecaster)</option>
                  </select>
                </div>

                <button
                  type="submit"
                  disabled={simLoading}
                  className="w-full inline-flex items-center justify-center space-x-2 px-4 py-2.5 text-xs font-semibold rounded-xl text-white bg-indigo-600 hover:bg-indigo-500 shadow-md shadow-indigo-600/30 transition disabled:opacity-50"
                >
                  <Send className="w-3.5 h-3.5" />
                  <span>{simLoading ? 'Computing Counterfactual...' : 'Run Model Simulation'}</span>
                </button>
              </form>
            </div>

            {/* Results Column (7 cols) */}
            <div className="lg:col-span-7 space-y-6">
              {/* Top Side-by-Side Comparison Banner */}
              <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs">
                <h3 className="text-sm font-bold text-slate-900 dark:text-white mb-4 flex items-center justify-between gap-2">
                  <span>Estimated Productivity Impact (Hypothetical)</span>
                  <span className="text-[11px] font-mono text-slate-400">
                    {activeDataSource} · Model: {activeTrainingSource}
                  </span>
                </h3>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-center">
                  {/* Baseline Card */}
                  <div className="p-4 rounded-xl bg-slate-50 dark:bg-slate-950/60 border border-slate-200/60 dark:border-slate-800">
                    <div className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
                      Baseline Prediction
                    </div>
                    <div className="mt-2 text-3xl font-extrabold text-slate-700 dark:text-slate-300">
                      {formatScore(liveBaselinePrediction, 1)}
                    </div>
                    <div className="text-[10px] text-slate-400 mt-1">
                      {baselineResp?.baseline_inputs
                        ? `Observed Actual: ${baselineResp.baseline_inputs.observed_productivity_score.toFixed(1)}`
                        : 'Global Model Anchor'}
                    </div>
                  </div>

                  {/* Delta Column */}
                  <div className="flex flex-col items-center justify-center py-2 sm:py-0">
                    <div
                      className={`inline-flex items-center space-x-1 px-3 py-1.5 rounded-full text-xs font-bold ${
                        liveDelta === null
                          ? 'bg-slate-800 text-slate-300 border border-slate-700'
                          : liveDelta >= 0
                          ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'
                          : 'bg-rose-500/10 text-rose-400 border border-rose-500/20'
                      }`}
                    >
                      {liveDelta !== null && liveDelta < 0 ? (
                        <TrendingDown className="w-4 h-4" />
                      ) : (
                        <TrendingUp className="w-4 h-4" />
                      )}
                      <span>
                        {liveDelta === null
                          ? 'Pending Run'
                          : `${liveDelta >= 0 ? '+' : ''}${liveDelta.toFixed(1)} Pts`}
                      </span>
                    </div>
                    <span className="text-[10px] text-slate-400 mt-1">Hypothetical Delta</span>
                  </div>

                  {/* Simulated Card */}
                  <div className="p-4 rounded-xl bg-indigo-50/50 dark:bg-indigo-950/20 border border-indigo-200/60 dark:border-indigo-900/40">
                    <div className="text-[11px] font-semibold text-indigo-400 uppercase tracking-wider">
                      Simulated Prediction
                    </div>
                    <div className="mt-2 text-3xl font-extrabold text-indigo-600 dark:text-indigo-400">
                      {liveSimulatedPrediction !== null ? formatScore(liveSimulatedPrediction, 1) : 'Run Model'}
                    </div>
                    <div className="text-[10px] text-slate-400 mt-1">
                      Hypothetical Counterfactual
                    </div>
                  </div>
                </div>
              </div>

              {/* Diverging Change Chart */}
              <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs">
                <h4 className="text-sm font-bold text-slate-900 dark:text-white mb-1">
                  Covariate Shifts Applied
                </h4>
                <p className="text-xs text-slate-500 dark:text-slate-400 mb-4">
                  Parameter differences relative to your persisted baseline ({baselineResp?.origin_date || 'Demo'}).
                </p>

                <div className="h-56 w-full">
                  <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                    <BarChart data={divergingData} margin={{ top: 10, right: 20, left: -20, bottom: 10 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.2} />
                      <XAxis dataKey="name" tick={{ fontSize: 11, fill: '#64748b' }} />
                      <YAxis tick={{ fontSize: 11, fill: '#64748b' }} />
                      <ReferenceLine y={0} stroke="#64748b" />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#0f172a',
                          border: '1px solid #334155',
                          borderRadius: '8px',
                          color: '#f8fafc',
                          fontSize: '12px',
                        }}
                        formatter={(val: unknown) => [`${Number(val) > 0 ? '+' : ''}${Number(val).toFixed(2)}`, 'Delta']}
                      />
                      <Bar dataKey="delta" radius={[4, 4, 4, 4]} isAnimationActive={false}>
                        {divergingData.map((entry, index) => (
                          <Cell key={`cell-${index}`} fill={entry.delta >= 0 ? '#10b981' : '#f43f5e'} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              {/* Parameter & Coupled Feature Recalculation Verification Table */}
              <div className="rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-xs">
                <div className="flex items-center justify-between gap-2 mb-3">
                  <h4 className="text-sm font-bold text-slate-900 dark:text-white">
                    Input Changes &amp; Coupled Feature Recalculation
                  </h4>
                  <span className="text-[11px] font-mono text-emerald-400">
                    {simResult ? 'Backend Engine Executed' : isExplicitDemo ? 'Demo Fixture' : 'Awaiting Submission'}
                  </span>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-50 dark:bg-slate-950 text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-800">
                      <tr>
                        <th className="px-3 py-2.5 font-semibold">Feature</th>
                        <th className="px-3 py-2.5 font-semibold">Baseline</th>
                        <th className="px-3 py-2.5 font-semibold">Simulated</th>
                        <th className="px-3 py-2.5 font-semibold">Delta</th>
                        <th className="px-3 py-2.5 font-semibold">Source</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800 text-slate-700 dark:text-slate-300">
                      {!isExplicitDemo && simResult?.applied_changes && simResult.applied_changes.length > 0 ? (
                        simResult.applied_changes.map((chg) => (
                          <tr key={chg.feature}>
                            <td className="px-3 py-2.5 font-medium">{formatFeatureLabel(chg.feature)}</td>
                            <td className="px-3 py-2.5 font-mono">{formatScore(chg.baseline_value, 2)}</td>
                            <td className="px-3 py-2.5 font-mono">{formatScore(chg.simulated_value, 2)}</td>
                            <td className="px-3 py-2.5 font-mono text-indigo-400">
                              {chg.delta !== null && chg.delta !== undefined
                                ? `${chg.delta >= 0 ? '+' : ''}${chg.delta.toFixed(2)}`
                                : 'N/A'}
                            </td>
                            <td className="px-3 py-2.5 text-[11px]">
                              {chg.recalculated ? (
                                <span className="text-cyan-400 font-medium">Backend Recalculated</span>
                              ) : (
                                <span className="text-slate-400">Modified Input</span>
                              )}
                            </td>
                          </tr>
                        ))
                      ) : (
                        <>
                          <tr>
                            <td className="px-3 py-2.5 font-medium">Daily Focus Hours</td>
                            <td className="px-3 py-2.5 font-mono">{baseFocus.toFixed(1)}h</td>
                            <td className="px-3 py-2.5 font-mono">{focusHours.toFixed(1)}h</td>
                            <td className="px-3 py-2.5 font-mono text-indigo-400">
                              {(focusHours - baseFocus).toFixed(1)}h
                            </td>
                            <td className="px-3 py-2.5 text-slate-400">Slider Input</td>
                          </tr>
                          <tr>
                            <td className="px-3 py-2.5 font-medium">Work Session Hours</td>
                            <td className="px-3 py-2.5 font-mono">{baseSession.toFixed(1)}h</td>
                            <td className="px-3 py-2.5 font-mono">{workSessionHours.toFixed(1)}h</td>
                            <td className="px-3 py-2.5 font-mono text-emerald-400">
                              {(workSessionHours - baseSession).toFixed(1)}h
                            </td>
                            <td className="px-3 py-2.5 text-slate-400">Slider Input</td>
                          </tr>
                          <tr>
                            <td className="px-3 py-2.5 font-medium">Nocturnal Sleep Hours</td>
                            <td className="px-3 py-2.5 font-mono">{baseSleep.toFixed(1)}h</td>
                            <td className="px-3 py-2.5 font-mono">{sleepHours.toFixed(1)}h</td>
                            <td className="px-3 py-2.5 font-mono text-cyan-400">
                              {(sleepHours - baseSleep).toFixed(1)}h
                            </td>
                            <td className="px-3 py-2.5 text-slate-400">Slider Input</td>
                          </tr>
                          <tr>
                            <td className="px-3 py-2.5 font-medium">Total Screen Hours</td>
                            <td className="px-3 py-2.5 font-mono">{baseScreen.toFixed(1)}h</td>
                            <td className="px-3 py-2.5 font-mono">{screenHours.toFixed(1)}h</td>
                            <td className="px-3 py-2.5 font-mono text-purple-400">
                              {(screenHours - baseScreen).toFixed(1)}h
                            </td>
                            <td className="px-3 py-2.5 text-slate-400">Slider Input</td>
                          </tr>
                          <tr>
                            <td className="px-3 py-2.5 font-medium">Daily Interruptions</td>
                            <td className="px-3 py-2.5 font-mono">{baseInterr}</td>
                            <td className="px-3 py-2.5 font-mono">{interruptions}</td>
                            <td className="px-3 py-2.5 font-mono text-amber-400">{interruptions - baseInterr}</td>
                            <td className="px-3 py-2.5 text-slate-400">Slider Input</td>
                          </tr>
                        </>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          </div>
        </>
      )}

      {/* Non-Causal Disclaimer & Provenance Transparency */}
      <div className="rounded-2xl bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-800 p-5 text-xs text-slate-600 dark:text-slate-400 space-y-2">
        <div className="flex items-center space-x-2 font-semibold text-slate-800 dark:text-slate-200">
          <HelpCircle className="w-4 h-4 text-indigo-500" />
          <span>Non-Causal Statistical Disclaimer &amp; Model Provenance</span>
        </div>
        <p className="leading-relaxed">
          {simResult?.non_causal_disclaimer ||
            'Simulated scores represent hypothetical associational calculations from Milestone 4 Linear Regression and Milestone 5 Temporal LSTM estimators. They do not imply causal efficacy or persist any changes to your stored telemetry.'}
        </p>
        <p className="leading-relaxed">
          Provenance: Input data = <code className="font-mono">{activeDataSource}</code> · Model training ={' '}
          <code className="font-mono">{activeTrainingSource}</code> (global synthetic cohort parameters; not individually
          trained on your records) · Scope = <code className="font-mono">{activeScope}</code>.
        </p>
      </div>
    </div>
  );
};
