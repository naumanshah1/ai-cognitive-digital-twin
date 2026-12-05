import React, { useCallback, useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  Sliders,
  Play,
  RotateCcw,
  MessageSquare,
  AlertTriangle,
  Info,
  CheckSquare,
  ArrowUpRight,
  ArrowDownRight,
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
import { api, ApiClientError } from '../../services/api';
import { useOptionalDemo } from '../../context/DemoContext';
import type {
  TelemetrySimulationBaselineResponse,
  TelemetrySimulationResponse,
} from '../../types/api';

const FEATURE_HUMAN_LABELS: Record<string, { label: string; unit: string }> = {
  sleep_hours: { label: 'Nightly Sleep', unit: 'hrs' },
  focus_duration_hours: { label: 'Deep Focus Hours', unit: 'hrs' },
  work_session_duration_hours: { label: 'Work Session Length', unit: 'hrs' },
  inactivity_duration_hours: { label: 'Break & Pause Time', unit: 'hrs' },
  interruption_count: { label: 'Daily Interruptions', unit: '/day' },
  screen_time_hours: { label: 'Daily Screen Time', unit: 'hrs' },
  tasks_planned: { label: 'Tasks Planned', unit: 'tasks' },
  tasks_completed: { label: 'Tasks Completed', unit: 'tasks' },
  work_session_utilization: { label: 'Focus Share of Workday', unit: 'ratio' },
  task_completion_rate: { label: 'Task Completion Rate', unit: 'ratio' },
  inactivity_ratio: { label: 'Pause Share of Workday', unit: 'ratio' },
};

export const UserWhatIfPage: React.FC = () => {
  const location = useLocation();
  const navigate = useNavigate();
  const { sourceFilter } = useOptionalDemo();

  const [baseline, setBaseline] = useState<TelemetrySimulationBaselineResponse | null>(null);
  const [loadingBaseline, setLoadingBaseline] = useState<boolean>(true);
  const [baselineError, setBaselineError] = useState<string | null>(null);

  const [taskType, setTaskType] = useState<'retrospective' | 'forecasting'>('retrospective');
  const [sleepHours, setSleepHours] = useState<number>(7.5);
  const [focusHours, setFocusHours] = useState<number>(4.5);
  const [workSessionHours, setWorkSessionHours] = useState<number>(6.5);
  const [breakHours, setBreakHours] = useState<number>(0.75);
  const [interruptions, setInterruptions] = useState<number>(3);
  const [screenHours, setScreenHours] = useState<number>(6.5);
  const [tasksPlanned, setTasksPlanned] = useState<number>(6);
  const [tasksCompleted, setTasksCompleted] = useState<number>(5);

  const [simLoading, setSimLoading] = useState<boolean>(false);
  const [simError, setSimError] = useState<string | null>(null);
  const [result, setResult] = useState<TelemetrySimulationResponse | null>(null);

  const applyBaseline = useCallback(
    (resp: TelemetrySimulationBaselineResponse | null, overrides?: Record<string, number>) => {
      if (!resp?.baseline_inputs) return;
      const b = resp.baseline_inputs;
      const nextSleep = overrides?.sleep_hours ?? b.sleep_hours;
      const nextFocus = overrides?.focus_duration_hours ?? b.focus_duration_hours;
      const nextBreak = overrides?.inactivity_duration_hours ?? b.inactivity_duration_hours;
      const nextSession = Math.max(
        overrides?.work_session_duration_hours ?? b.work_session_duration_hours,
        nextFocus + nextBreak,
        nextFocus
      );
      const nextScreen = overrides?.screen_time_hours ?? b.screen_time_hours;
      const nextInt = overrides?.interruption_count ?? b.interruption_count;
      const nextPlanned = overrides?.tasks_planned ?? b.tasks_planned;
      const nextCompleted = Math.min(
        nextPlanned,
        overrides?.tasks_completed ?? b.tasks_completed
      );

      setSleepHours(Number(nextSleep.toFixed(1)));
      setFocusHours(Number(nextFocus.toFixed(1)));
      setBreakHours(Number(nextBreak.toFixed(2)));
      setWorkSessionHours(Number(Math.min(16, nextSession).toFixed(1)));
      setScreenHours(Number(nextScreen.toFixed(1)));
      setInterruptions(Math.round(nextInt));
      setTasksPlanned(Math.max(1, Math.round(nextPlanned)));
      setTasksCompleted(Math.max(0, Math.round(nextCompleted)));
    },
    []
  );

  useEffect(() => {
    let active = true;
    const load = async () => {
      setLoadingBaseline(true);
      setBaselineError(null);
      setResult(null);
      try {
        const res = await api.getSimulationBaseline(undefined, sourceFilter);
        if (!active) return;
        setBaseline(res);
        const stateOverrides = (location.state as { presetParams?: Record<string, number> } | null)?.presetParams;
        applyBaseline(res, stateOverrides);
        if (active) setLoadingBaseline(false);
      } catch (err: unknown) {
        if (!active) return;
        setBaselineError(
          err instanceof ApiClientError ? err.message : 'Unable to load your baseline measurements.'
        );
      } finally {
        if (active) setLoadingBaseline(false);
      }
    };
    load();
    return () => {
      active = false;
    };
  }, [sourceFilter, applyBaseline, location.state]);

  const handleFocusChange = (val: number) => {
    const next = Number(val.toFixed(1));
    setFocusHours(next);
    if (next > workSessionHours) {
      setWorkSessionHours(Number(Math.min(16, next + breakHours).toFixed(1)));
    }
  };

  const handleBreakChange = (val: number) => {
    const next = Number(val.toFixed(2));
    setBreakHours(next);
    if (next > workSessionHours) {
      setWorkSessionHours(Number(Math.min(16, Math.max(focusHours, next)).toFixed(1)));
    }
  };

  const handleTasksPlannedChange = (val: number) => {
    const p = Math.max(1, Math.min(30, Math.round(val)));
    setTasksPlanned(p);
    if (tasksCompleted > p) {
      setTasksCompleted(p);
    }
  };

  const handleApplyPreset = (preset: 'sleep_plus' | 'screen_less' | 'focus_plus' | 'fewer_interr') => {
    if (!baseline?.baseline_inputs) return;
    const b = baseline.baseline_inputs;
    setSimError(null);
    if (preset === 'sleep_plus') {
      applyBaseline(baseline, { sleep_hours: Math.min(10, Number((b.sleep_hours + 1.0).toFixed(1))) });
    } else if (preset === 'screen_less') {
      applyBaseline(baseline, { screen_time_hours: Math.max(2, Number((b.screen_time_hours - 1.5).toFixed(1))) });
    } else if (preset === 'focus_plus') {
      const nextF = Math.min(12, Number((b.focus_duration_hours + 1.0).toFixed(1)));
      applyBaseline(baseline, {
        focus_duration_hours: nextF,
        work_session_duration_hours: Math.max(b.work_session_duration_hours, nextF + b.inactivity_duration_hours),
      });
    } else if (preset === 'fewer_interr') {
      applyBaseline(baseline, {
        interruption_count: Math.max(0, Math.round(b.interruption_count - 2)),
        inactivity_duration_hours: Math.max(0.5, Number(b.inactivity_duration_hours.toFixed(2))),
      });
    }
  };

  const handleReset = () => {
    setSimError(null);
    setResult(null);
    applyBaseline(baseline);
  };

  const handleRunSimulation = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!baseline?.has_data) return;
    setSimLoading(true);
    setSimError(null);

    try {
      const res = await api.runSimulation(
        {
          task_type: taskType,
          parameter_mode: 'absolute',
          modifications: {
            sleep_hours: sleepHours,
            focus_duration_hours: focusHours,
            work_session_duration_hours: Math.max(workSessionHours, focusHours, breakHours),
            inactivity_duration_hours: Math.min(breakHours, Math.max(workSessionHours, focusHours)),
            interruption_count: interruptions,
            screen_time_hours: screenHours,
            tasks_planned: tasksPlanned,
            tasks_completed: Math.min(tasksCompleted, tasksPlanned),
          },
        },
        undefined,
        sourceFilter
      );
      setResult(res);
    } catch (err: unknown) {
      setSimError(
        err instanceof ApiClientError ? err.message : 'Unable to calculate scenario projection.'
      );
    } finally {
      setSimLoading(false);
    }
  };

  const handleDiscussWithTwin = () => {
    const baseScore = result?.baseline_prediction ?? baseline?.retrospective_baseline_prediction;
    const projScore = result?.simulated_prediction;
    const question = result
      ? `In my What-If simulation, adjusting sleep to ${sleepHours}h, deep focus to ${focusHours}h, screen time to ${screenHours}h, and breaks to ${breakHours}h moved my estimated score from ${baseScore?.toFixed(1) ?? 'baseline'} to ${projScore?.toFixed(1) ?? 'projected'}. How should I interpret this safely?`
      : `What might happen if I sleep ${sleepHours}h and adjust my deep focus to ${focusHours}h per day?`;
    navigate('/app/ask', {
      state: {
        initialQuestion: question,
        simulationParams: {
          sleep_hours: sleepHours,
          focus_duration_hours: focusHours,
          screen_time_hours: screenHours,
        },
      },
    });
  };

  const basePred =
    result?.baseline_prediction ??
    (taskType === 'forecasting'
      ? baseline?.forecasting_baseline_prediction
      : baseline?.retrospective_baseline_prediction) ??
    baseline?.baseline_inputs?.observed_productivity_score ??
    null;
  const projPred = result?.simulated_prediction ?? null;
  const deltaPts = result?.prediction_delta ?? null;
  const deltaPct =
    basePred !== null && basePred > 0 && deltaPts !== null
      ? (deltaPts / basePred) * 100
      : null;

  const chartData =
    result && basePred !== null && projPred !== null
      ? [
          { name: 'Current Baseline', score: Number(basePred.toFixed(1)), fill: '#132030' },
          { name: 'Hypothetical Scenario', score: Number(projPred.toFixed(1)), fill: '#0D5C54' },
        ]
      : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#8A6228] mb-1">
            Personal Scenario Studio
          </p>
          <h1 className="font-display text-3xl sm:text-4xl font-bold text-[#141C24]">
            What If? Simulation
          </h1>
          <p className="mt-1.5 text-sm text-[#4E5661] max-w-2xl">
            Experiment safely with sleep, focus blocks, breaks, and screen time against your real baseline — without altering your saved history.
          </p>
        </div>

        <button
          type="button"
          onClick={handleReset}
          disabled={!baseline?.has_data}
          className="inline-flex items-center px-4 py-2 rounded-lg text-xs font-semibold bg-white border border-[#E6DFD3] text-[#141C24] hover:bg-[#F6F2EA] disabled:opacity-50 self-start sm:self-auto"
        >
          <RotateCcw className="w-3.5 h-3.5 mr-1.5" />
          <span>Reset to baseline</span>
        </button>
      </div>

      {baselineError && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-sm text-rose-800">
          {baselineError}
        </div>
      )}

      {loadingBaseline ? (
        <div className="py-20 flex flex-col items-center text-[#4E5661] text-sm">
          <div className="w-7 h-7 border-2 border-[#0D5C54]/25 border-t-[#0D5C54] rounded-full animate-spin mb-3" />
          <span>Loading your baseline day...</span>
        </div>
      ) : !baseline?.has_data || !baseline.baseline_inputs ? (
        <div className="luxury-card rounded-2xl p-8 sm:p-10 text-center space-y-4">
          <Sliders className="w-8 h-8 text-[#0D5C54] mx-auto" />
          <div className="max-w-md mx-auto space-y-1.5">
            <h2 className="font-display text-2xl font-bold text-[#141C24]">
              Log your first check-in to unlock What If?
            </h2>
            <p className="text-sm text-[#4E5661]">
              Simulations anchor directly to your latest logged entry so comparisons stay personal rather than generic.
            </p>
          </div>
          <Link
            to="/app/checkin"
            className="inline-flex items-center px-6 py-2.5 rounded-lg text-sm font-semibold text-white bg-[#0D5C54] hover:bg-[#094740]"
          >
            <CheckSquare className="w-4 h-4 mr-2" />
            <span>Start Daily Check-in</span>
          </Link>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          {/* Left: Interactive Controls */}
          <form onSubmit={handleRunSimulation} noValidate className="lg:col-span-5 luxury-card rounded-2xl p-6 space-y-5">
            <div className="flex items-center justify-between border-b border-[#E6DFD3]/70 pb-3.5">
              <div>
                <h2 className="font-display text-lg font-bold text-[#141C24]">Adjust Your Routine</h2>
                <p className="text-[11px] text-[#727983]">
                  Anchored to {baseline.origin_date} baseline
                </p>
              </div>
              <div className="inline-flex bg-[#F6F2EA] p-0.5 rounded-lg border border-[#E6DFD3] text-[11px] font-semibold">
                <button
                  type="button"
                  onClick={() => setTaskType('retrospective')}
                  className={`px-2.5 py-1 rounded-md transition ${
                    taskType === 'retrospective' ? 'bg-[#132030] text-white' : 'text-[#4E5661]'
                  }`}
                >
                  Same-day
                </button>
                <button
                  type="button"
                  disabled={!baseline.forecasting_eligible}
                  title={baseline.forecasting_reason || 'Requires 7 consecutive daily entries'}
                  onClick={() => setTaskType('forecasting')}
                  className={`px-2.5 py-1 rounded-md transition disabled:opacity-40 ${
                    taskType === 'forecasting' ? 'bg-[#132030] text-white' : 'text-[#4E5661]'
                  }`}
                >
                  Next-day
                </button>
              </div>
            </div>

            {/* Preset Chips */}
            <div className="space-y-1.5">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-[#727983]">
                Quick ideas
              </span>
              <div className="flex flex-wrap gap-1.5">
                <button
                  type="button"
                  onClick={() => handleApplyPreset('sleep_plus')}
                  className="px-2.5 py-1 rounded-full text-xs font-medium bg-[#F6F2EA] hover:bg-[#EAE3D5] text-[#141C24] border border-[#E6DFD3]"
                >
                  +1h Sleep
                </button>
                <button
                  type="button"
                  onClick={() => handleApplyPreset('focus_plus')}
                  className="px-2.5 py-1 rounded-full text-xs font-medium bg-[#F6F2EA] hover:bg-[#EAE3D5] text-[#141C24] border border-[#E6DFD3]"
                >
                  +1h Focus
                </button>
                <button
                  type="button"
                  onClick={() => handleApplyPreset('screen_less')}
                  className="px-2.5 py-1 rounded-full text-xs font-medium bg-[#F6F2EA] hover:bg-[#EAE3D5] text-[#141C24] border border-[#E6DFD3]"
                >
                  -1.5h Screen time
                </button>
                <button
                  type="button"
                  onClick={() => handleApplyPreset('fewer_interr')}
                  className="px-2.5 py-1 rounded-full text-xs font-medium bg-[#F6F2EA] hover:bg-[#EAE3D5] text-[#141C24] border border-[#E6DFD3]"
                >
                  Calmer interruptions
                </button>
              </div>
            </div>

            {/* Sliders */}
            <div className="space-y-4">
              <div>
                <div className="flex justify-between text-xs font-semibold text-[#141C24] mb-1">
                  <label htmlFor="sim-sleep">Sleep duration</label>
                  <span className="text-[#0D5C54] tabular-nums">{sleepHours.toFixed(1)} hrs</span>
                </div>
                <input
                  id="sim-sleep"
                  type="range"
                  min="4"
                  max="11"
                  step="0.5"
                  value={sleepHours}
                  onChange={(e) => setSleepHours(parseFloat(e.target.value))}
                  className="w-full accent-[#0D5C54]"
                />
              </div>

              <div>
                <div className="flex justify-between text-xs font-semibold text-[#141C24] mb-1">
                  <label htmlFor="sim-focus">Deep focus hours</label>
                  <span className="text-[#0D5C54] tabular-nums">{focusHours.toFixed(1)} hrs</span>
                </div>
                <input
                  id="sim-focus"
                  type="range"
                  min="0.5"
                  max="12"
                  step="0.5"
                  value={focusHours}
                  onChange={(e) => handleFocusChange(parseFloat(e.target.value))}
                  className="w-full accent-[#0D5C54]"
                />
              </div>

              <div>
                <div className="flex justify-between text-xs font-semibold text-[#141C24] mb-1">
                  <label htmlFor="sim-breaks">Rest &amp; break time</label>
                  <span className="text-[#0D5C54] tabular-nums">{breakHours.toFixed(2)} hrs</span>
                </div>
                <input
                  id="sim-breaks"
                  type="range"
                  min="0"
                  max="4"
                  step="0.25"
                  value={breakHours}
                  onChange={(e) => handleBreakChange(parseFloat(e.target.value))}
                  className="w-full accent-[#0D5C54]"
                />
              </div>

              <div>
                <div className="flex justify-between text-xs font-semibold text-[#141C24] mb-1">
                  <label htmlFor="sim-screen">Total screen time</label>
                  <span className="text-[#0D5C54] tabular-nums">{screenHours.toFixed(1)} hrs</span>
                </div>
                <input
                  id="sim-screen"
                  type="range"
                  min="1"
                  max="15"
                  step="0.5"
                  value={screenHours}
                  onChange={(e) => setScreenHours(parseFloat(e.target.value))}
                  className="w-full accent-[#0D5C54]"
                />
              </div>

              <div>
                <div className="flex justify-between text-xs font-semibold text-[#141C24] mb-1">
                  <label htmlFor="sim-interruptions">Interruptions per day</label>
                  <span className="text-[#0D5C54] tabular-nums">{interruptions}</span>
                </div>
                <input
                  id="sim-interruptions"
                  type="range"
                  min="0"
                  max="20"
                  step="1"
                  value={interruptions}
                  onChange={(e) => setInterruptions(parseInt(e.target.value, 10))}
                  className="w-full accent-[#0D5C54]"
                />
              </div>

              <div className="grid grid-cols-2 gap-3 pt-1">
                <div>
                  <label htmlFor="sim-planned" className="block text-xs font-semibold text-[#141C24] mb-1">
                    Tasks planned
                  </label>
                  <input
                    id="sim-planned"
                    type="number"
                    min="1"
                    max="30"
                    value={tasksPlanned}
                    onChange={(e) => handleTasksPlannedChange(parseInt(e.target.value || '1', 10))}
                    className="w-full px-3 py-2 rounded-lg bg-[#FBF9F5] border border-[#E6DFD3] text-sm text-[#141C24] tabular-nums"
                  />
                </div>
                <div>
                  <label htmlFor="sim-completed" className="block text-xs font-semibold text-[#141C24] mb-1">
                    Tasks completed
                  </label>
                  <input
                    id="sim-completed"
                    type="number"
                    min="0"
                    max={tasksPlanned}
                    value={tasksCompleted}
                    onChange={(e) =>
                      setTasksCompleted(Math.min(tasksPlanned, Math.max(0, parseInt(e.target.value || '0', 10))))
                    }
                    className="w-full px-3 py-2 rounded-lg bg-[#FBF9F5] border border-[#E6DFD3] text-sm text-[#141C24] tabular-nums"
                  />
                </div>
              </div>
            </div>

            {simError && (
              <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-800">
                {simError}
              </div>
            )}

            <button
              type="submit"
              disabled={simLoading}
              className="w-full flex items-center justify-center py-3 px-5 rounded-lg text-sm font-semibold text-white bg-[#0D5C54] hover:bg-[#094740] transition-colors disabled:opacity-50"
            >
              <Play className="w-4 h-4 mr-2" />
              <span>{simLoading ? 'Calculating estimate...' : 'Run Hypothetical Scenario'}</span>
            </button>
          </form>

          {/* Right: Comparison Results */}
          <div className="lg:col-span-7 space-y-5">
            {/* Hero Score Cards */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div className="luxury-card rounded-2xl p-5">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-[#727983]">
                  Current Baseline
                </span>
                <p className="font-display text-3xl font-bold text-[#141C24] mt-2 tabular-nums">
                  {basePred !== null ? basePred.toFixed(1) : '—'}
                </p>
                <p className="text-xs text-[#727983] mt-1">Observed anchor score</p>
              </div>

              <div className="rounded-2xl bg-[#132030] text-white p-5 border border-[#243449]">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-[#E3C284]">
                  Projected Estimate
                </span>
                <p className="font-display text-3xl font-bold text-white mt-2 tabular-nums">
                  {projPred !== null ? projPred.toFixed(1) : '—'}
                </p>
                <p className="text-xs text-slate-300 mt-1">
                  {result ? 'Hypothetical model output' : 'Run scenario to compare'}
                </p>
              </div>

              <div className="luxury-card rounded-2xl p-5">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-[#727983]">
                  Estimated Difference
                </span>
                <div className="flex items-baseline space-x-2 mt-2">
                  <p
                    className={`font-display text-3xl font-bold tabular-nums ${
                      deltaPts === null
                        ? 'text-[#141C24]'
                        : deltaPts >= 0
                        ? 'text-[#0D5C54]'
                        : 'text-[#8A6228]'
                    }`}
                  >
                    {deltaPts !== null ? `${deltaPts >= 0 ? '+' : ''}${deltaPts.toFixed(1)}` : '—'}
                  </p>
                  {deltaPts !== null && deltaPts >= 0 && (
                    <ArrowUpRight className="w-4 h-4 text-[#0D5C54]" />
                  )}
                  {deltaPts !== null && deltaPts < 0 && (
                    <ArrowDownRight className="w-4 h-4 text-[#8A6228]" />
                  )}
                </div>
                <p className="text-xs text-[#727983] mt-1 tabular-nums">
                  {deltaPct !== null ? `${deltaPct >= 0 ? '+' : ''}${deltaPct.toFixed(1)}% vs baseline` : 'Points shift'}
                </p>
              </div>
            </div>

            {result ? (
              <>
                {/* Before vs After Bar Chart */}
                <section className="luxury-card rounded-2xl p-6 space-y-4">
                  <div className="flex items-center justify-between">
                    <div>
                      <h3 className="font-display text-lg font-bold text-[#141C24]">
                        Baseline vs. Projected Scenario
                      </h3>
                      <p className="text-xs text-[#727983]">
                        Hypothetical productivity index comparison ({result.origin_date})
                      </p>
                    </div>
                    <span className="px-2.5 py-1 rounded-full text-[11px] font-semibold bg-[#FAF3E3] text-[#5D4118] border border-[#E3C284]">
                      Model Estimate
                    </span>
                  </div>

                  <div className="h-44 w-full">
                    <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                      <BarChart layout="vertical" data={chartData} margin={{ top: 4, right: 20, left: 20, bottom: 4 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#E6DFD3" horizontal={false} />
                        <XAxis type="number" domain={[0, 100]} tick={{ fill: '#727983', fontSize: 11 }} />
                        <YAxis type="category" dataKey="name" width={140} tick={{ fill: '#141C24', fontSize: 12 }} />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: '#ffffff',
                            borderColor: '#E6DFD3',
                            borderRadius: '10px',
                            fontSize: '12px',
                          }}
                        />
                        <Bar dataKey="score" name="Productivity index" radius={[0, 6, 6, 0]} barSize={28} isAnimationActive={false}>
                          {chartData.map((entry, idx) => (
                            <Cell key={`cell-${idx}`} fill={entry.fill} />
                          ))}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </div>

                  <div className="pt-2 flex flex-wrap items-center justify-between gap-3 border-t border-[#E6DFD3]/70">
                    <p className="text-xs text-[#4E5661] max-w-md">
                      Want help turning this hypothetical scenario into a realistic plan for tomorrow?
                    </p>
                    <button
                      type="button"
                      onClick={handleDiscussWithTwin}
                      className="inline-flex items-center px-4 py-2 rounded-lg text-xs font-semibold bg-[#132030] hover:bg-[#1E3148] text-white transition-colors"
                    >
                      <MessageSquare className="w-3.5 h-3.5 mr-1.5 text-[#E3C284]" />
                      <span>Discuss with Ask Your Twin</span>
                    </button>
                  </div>
                </section>

                {/* Changed Inputs Table */}
                {result.applied_changes.length > 0 && (
                  <section className="luxury-card rounded-2xl p-6 space-y-3">
                    <h3 className="text-sm font-bold text-[#141C24]">What Changed in This Scenario</h3>
                    <div className="overflow-x-auto">
                      <table className="w-full text-xs text-left">
                        <thead>
                          <tr className="border-b border-[#E6DFD3] text-[#727983]">
                            <th className="py-2 pr-4 font-semibold">Factor</th>
                            <th className="py-2 pr-4 font-semibold">Baseline</th>
                            <th className="py-2 pr-4 font-semibold">Scenario</th>
                            <th className="py-2 font-semibold">Difference</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[#E6DFD3]/60 tabular-nums">
                          {result.applied_changes.map((ch) => {
                            const meta = FEATURE_HUMAN_LABELS[ch.feature] || {
                              label: ch.feature.replace(/_/g, ' '),
                              unit: '',
                            };
                            return (
                              <tr key={ch.feature}>
                                <td className="py-2.5 pr-4 font-medium text-[#141C24]">
                                  {meta.label}
                                  {ch.recalculated && (
                                    <span className="ml-1.5 text-[10px] text-[#727983]">(derived)</span>
                                  )}
                                </td>
                                <td className="py-2.5 pr-4 text-[#4E5661]">
                                  {ch.baseline_value !== null && ch.baseline_value !== undefined
                                    ? `${ch.baseline_value} ${meta.unit}`
                                    : '—'}
                                </td>
                                <td className="py-2.5 pr-4 font-semibold text-[#141C24]">
                                  {ch.simulated_value !== null && ch.simulated_value !== undefined
                                    ? `${ch.simulated_value} ${meta.unit}`
                                    : '—'}
                                </td>
                                <td
                                  className={`py-2.5 font-semibold ${
                                    (ch.delta ?? 0) === 0
                                      ? 'text-[#727983]'
                                      : (ch.delta ?? 0) > 0
                                      ? 'text-[#0D5C54]'
                                      : 'text-[#8A6228]'
                                  }`}
                                >
                                  {ch.delta !== null && ch.delta !== undefined
                                    ? `${ch.delta > 0 ? '+' : ''}${ch.delta}`
                                    : '—'}
                                </td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  </section>
                )}

                {result.warnings.length > 0 && (
                  <div className="rounded-xl bg-[#FAF3E3] border border-[#E3C284] p-4 space-y-1 text-xs text-[#5D4118]">
                    <div className="flex items-center space-x-1.5 font-semibold">
                      <AlertTriangle className="w-4 h-4 shrink-0" />
                      <span>Scenario assumptions to keep in mind</span>
                    </div>
                    <ul className="list-disc pl-5 space-y-0.5">
                      {result.warnings.map((w, i) => (
                        <li key={i}>{w}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </>
            ) : (
              <div className="luxury-card rounded-2xl p-8 text-center space-y-3">
                <p className="font-display text-xl font-bold text-[#141C24]">
                  Adjust any habit slider on the left and run your scenario
                </p>
                <p className="text-sm text-[#4E5661] max-w-md mx-auto leading-relaxed">
                  You will see how your estimated daily score compares against your latest recorded day ({baseline.origin_date}), without saving or changing any personal history.
                </p>
              </div>
            )}

            <div className="luxury-surface rounded-xl px-4 py-3 flex items-start space-x-2.5 text-xs text-[#4E5661]">
              <Info className="w-4 h-4 text-[#0D5C54] shrink-0 mt-0.5" />
              <span>
                {result?.non_causal_disclaimer ||
                  'Every simulation produces a hypothetical estimate computed using shared baseline models evaluated over your records — never a proven causal guarantee, and never saved over your real check-ins.'}
              </span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
