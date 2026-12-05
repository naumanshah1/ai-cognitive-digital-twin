import React, { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  BarChart,
  Bar,
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from 'recharts';
import { Calendar, CheckSquare, Sparkles, Info, ArrowUpRight, ArrowDownRight } from 'lucide-react';
import { api, ApiClientError } from '../../services/api';
import { useOptionalDemo } from '../../context/DemoContext';
import type { ForecastPreview, TelemetryRecord } from '../../types/api';

const PERIOD_OPTIONS: Array<{ label: string; days: number }> = [
  { label: '7 days', days: 7 },
  { label: '14 days', days: 14 },
  { label: '30 days', days: 30 },
];

const shortDateLabel = (iso: string): string => {
  const dt = new Date(`${iso}T12:00:00`);
  if (Number.isNaN(dt.getTime())) return iso;
  return new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric' }).format(dt);
};

export const MyProgressPage: React.FC = () => {
  const { sourceFilter } = useOptionalDemo();
  const [days, setDays] = useState<number>(14);
  const [records, setRecords] = useState<TelemetryRecord[]>([]);
  const [forecast, setForecast] = useState<ForecastPreview | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const loadProgress = async () => {
      setLoading(true);
      setError(null);
      try {
        const [telRes, analysisRes] = await Promise.all([
          api.getTelemetry({ limit: days, order: 'desc', source_filter: sourceFilter }),
          api.getUserBehaviouralInsights(days, sourceFilter),
        ]);
        if (!active) return;
        setRecords([...telRes.items].reverse());
        setForecast(analysisRes.forecast_preview ?? null);
      } catch (err: unknown) {
        if (!active) return;
        setError(err instanceof ApiClientError ? err.message : 'Unable to load progress trends.');
      } finally {
        if (active) setLoading(false);
      }
    };
    loadProgress();
    return () => {
      active = false;
    };
  }, [days, sourceFilter]);

  const chartRows = useMemo(() => {
    return records.map((r) => ({
      dateLabel: shortDateLabel(r.record_date),
      sleep: Number(r.sleep_hours.toFixed(1)),
      focus: Number(r.focus_duration_hours.toFixed(1)),
      screenTime: Number(r.screen_time_hours.toFixed(1)),
      productivity: Number(r.productivity_score.toFixed(1)),
      energy:
        r.energy_level !== null && r.energy_level !== undefined
          ? r.energy_level
          : (r.mood_score ?? 3) * 2,
      stress:
        r.stress_level_10 !== null && r.stress_level_10 !== undefined
          ? r.stress_level_10
          : (r.perceived_stress ?? 3) * 2,
      tasksPlanned: r.tasks_planned,
      tasksCompleted: r.tasks_completed,
      completionPct:
        r.tasks_planned > 0 ? Math.round((100 * r.tasks_completed) / r.tasks_planned) : 0,
    }));
  }, [records]);

  const summaryStats = useMemo(() => {
    if (!records.length) return null;
    const n = records.length;
    const mean = (arr: number[]) => arr.reduce((a, b) => a + b, 0) / n;
    const half = Math.floor(n / 2);
    const earlyFocus = half >= 2 ? mean(records.slice(0, half).map((r) => r.focus_duration_hours)) : null;
    const recentFocus = half >= 2 ? mean(records.slice(-half).map((r) => r.focus_duration_hours)) : null;
    const earlySleep = half >= 2 ? mean(records.slice(0, half).map((r) => r.sleep_hours)) : null;
    const recentSleep = half >= 2 ? mean(records.slice(-half).map((r) => r.sleep_hours)) : null;

    const prodVals = records.map((r) => r.productivity_score);
    const prodMean = mean(prodVals);
    const prodStd =
      n > 1
        ? Math.sqrt(prodVals.reduce((acc, v) => acc + (v - prodMean) ** 2, 0) / (n - 1))
        : 0;

    return {
      sleep: mean(records.map((r) => r.sleep_hours)).toFixed(1),
      focus: mean(records.map((r) => r.focus_duration_hours)).toFixed(1),
      completion: Math.round(mean(chartRows.map((c) => c.completionPct))),
      productivity: prodMean.toFixed(1),
      consistencyLabel: prodStd <= 8 ? 'Steady' : prodStd <= 14 ? 'Moderate swing' : 'Varied',
      focusDelta:
        earlyFocus !== null && recentFocus !== null ? Number((recentFocus - earlyFocus).toFixed(1)) : null,
      sleepDelta:
        earlySleep !== null && recentSleep !== null ? Number((recentSleep - earlySleep).toFixed(1)) : null,
    };
  }, [records, chartRows]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#8A6228] mb-1">
            Your Progress · Longitudinal View
          </p>
          <h1 className="font-display text-3xl sm:text-4xl font-bold text-[#141C24]">
            My Progress
          </h1>
          <p className="mt-1.5 text-sm text-[#4E5661]">
            Sleep, deep focus, task follow-through, productivity consistency, and next-day trajectory estimates.
          </p>
        </div>

        <div className="inline-flex bg-white border border-[#E6DFD3] rounded-lg p-1 shadow-2xs self-start">
          {PERIOD_OPTIONS.map((opt) => (
            <button
              key={opt.days}
              type="button"
              onClick={() => setDays(opt.days)}
              className={`px-3.5 py-1.5 rounded-md text-xs font-semibold transition-colors ${
                days === opt.days
                  ? 'bg-[#132030] text-white'
                  : 'text-[#4E5661] hover:text-[#141C24]'
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-sm text-rose-800">
          {error}
        </div>
      )}

      {loading ? (
        <div className="py-20 flex flex-col items-center text-[#4E5661] text-sm">
          <div className="w-7 h-7 border-2 border-[#0D5C54]/25 border-t-[#0D5C54] rounded-full animate-spin mb-3" />
          <span>Loading your progress trends...</span>
        </div>
      ) : records.length === 0 ? (
        <div className="luxury-card rounded-2xl p-8 text-center space-y-4">
          <Calendar className="w-8 h-8 text-[#0D5C54] mx-auto" />
          <div className="space-y-1">
            <h2 className="font-display text-xl font-bold text-[#141C24]">
              Start with your first daily check-in
            </h2>
            <p className="text-sm text-[#4E5661] max-w-md mx-auto">
              Your personal insights will appear as you log your daily activity, building clear trends for your sleep, focus, and daily tasks.
            </p>
          </div>
          <Link
            to="/app/checkin"
            className="inline-flex items-center px-5 py-2.5 rounded-lg text-sm font-semibold text-white bg-[#0D5C54] hover:bg-[#094740]"
          >
            <CheckSquare className="w-4 h-4 mr-2" />
            <span>Start Daily Check-in</span>
          </Link>
        </div>
      ) : (
        <>
          {records.length < 5 && (
            <div className="rounded-xl bg-[#FAF3E3]/70 border border-[#E3C284]/70 px-4 py-3 text-xs text-[#5D4118]">
              <strong>Your productivity trends are building</strong> ({records.length}{' '}
              {records.length === 1 ? 'day' : 'days'} logged). More observations will help identify
              meaningful patterns.
            </div>
          )}

          {summaryStats && (
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
              <div className="luxury-card rounded-2xl p-5">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-[#727983]">Avg Sleep</p>
                <p className="font-display text-3xl font-bold text-[#141C24] mt-1 tabular-nums">
                  {summaryStats.sleep}h
                </p>
                {summaryStats.sleepDelta !== null && (
                  <p className="text-xs text-[#4E5661] mt-1 inline-flex items-center tabular-nums">
                    {summaryStats.sleepDelta >= 0 ? (
                      <ArrowUpRight className="w-3.5 h-3.5 text-[#0D5C54] mr-0.5" />
                    ) : (
                      <ArrowDownRight className="w-3.5 h-3.5 text-[#8A6228] mr-0.5" />
                    )}
                    {summaryStats.sleepDelta >= 0 ? '+' : ''}
                    {summaryStats.sleepDelta}h vs earlier half
                  </p>
                )}
              </div>

              <div className="luxury-card rounded-2xl p-5">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-[#727983]">Avg Focus</p>
                <p className="font-display text-3xl font-bold text-[#141C24] mt-1 tabular-nums">
                  {summaryStats.focus}h
                </p>
                {summaryStats.focusDelta !== null && (
                  <p className="text-xs text-[#4E5661] mt-1 inline-flex items-center tabular-nums">
                    {summaryStats.focusDelta >= 0 ? (
                      <ArrowUpRight className="w-3.5 h-3.5 text-[#0D5C54] mr-0.5" />
                    ) : (
                      <ArrowDownRight className="w-3.5 h-3.5 text-[#8A6228] mr-0.5" />
                    )}
                    {summaryStats.focusDelta >= 0 ? '+' : ''}
                    {summaryStats.focusDelta}h vs earlier half
                  </p>
                )}
              </div>

              <div className="luxury-card rounded-2xl p-5">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-[#727983]">Task Follow-Through</p>
                <p className="font-display text-3xl font-bold text-[#141C24] mt-1 tabular-nums">
                  {summaryStats.completion}%
                </p>
                <p className="text-xs text-[#727983] mt-1">Average completion rate</p>
              </div>

              <div className="luxury-card rounded-2xl p-5">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-[#727983]">Consistency</p>
                <p className="font-display text-3xl font-bold text-[#141C24] mt-1 tabular-nums">
                  {summaryStats.productivity}
                </p>
                <p className="text-xs text-[#0D5C54] font-medium mt-1">
                  Avg score · {summaryStats.consistencyLabel}
                </p>
              </div>
            </div>
          )}

          {/* Clearly Labeled LSTM Next-Day Estimate Banner */}
          {forecast && (
            <section className="rounded-2xl bg-[#132030] text-white p-6 border border-[#243449] flex flex-col md:flex-row md:items-center md:justify-between gap-4">
              <div className="space-y-1.5">
                <div className="inline-flex items-center space-x-2 text-[11px] font-semibold uppercase tracking-wider text-[#E3C284]">
                  <Sparkles className="w-3.5 h-3.5" />
                  <span>Model Estimate · Not a Recorded Day</span>
                </div>
                <p className="text-sm text-slate-100 leading-relaxed max-w-2xl">{forecast.explanation}</p>
                <p className="text-[11px] text-slate-300 flex items-center space-x-1">
                  <Info className="w-3 h-3 shrink-0" />
                  <span>{forecast.disclaimer}</span>
                </p>
              </div>
              {forecast.eligible && forecast.predicted_score !== null && forecast.predicted_score !== undefined && (
                <div className="rounded-xl bg-white/10 border border-white/15 px-5 py-3 text-center shrink-0">
                  <span className="text-[10px] uppercase tracking-wider text-[#E3C284] block">
                    Next-Day Estimate
                  </span>
                  <span className="font-display text-3xl font-bold text-white tabular-nums">
                    {forecast.predicted_score.toFixed(1)}
                  </span>
                  <span className="text-xs text-slate-300 ml-1">/ 100</span>
                </div>
              )}
            </section>
          )}

          {/* Chart 1: Sleep & Deep Focus */}
          <section className="luxury-card rounded-2xl p-6">
            <div className="mb-4">
              <h2 className="font-display text-lg font-bold text-[#141C24]">Sleep &amp; Deep Focus Hours</h2>
              <p className="text-xs text-[#727983]">Nightly rest compared alongside daily deep focus across {records.length} days</p>
            </div>
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                <AreaChart data={chartRows} margin={{ top: 10, right: 10, left: -16, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E6DFD3" vertical={false} />
                  <XAxis dataKey="dateLabel" tick={{ fill: '#727983', fontSize: 12 }} axisLine={false} tickLine={false} />
                  <YAxis tick={{ fill: '#727983', fontSize: 12 }} axisLine={false} tickLine={false} unit="h" />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#ffffff',
                      borderColor: '#E6DFD3',
                      borderRadius: '10px',
                      fontSize: '12px',
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: '12px' }} />
                  <Area type="monotone" dataKey="sleep" name="Sleep (hrs)" stroke="#B4833E" fill="#B4833E" fillOpacity={0.14} strokeWidth={2} isAnimationActive={false} />
                  <Area type="monotone" dataKey="focus" name="Deep focus (hrs)" stroke="#0D5C54" fill="#0D5C54" fillOpacity={0.16} strokeWidth={2.2} isAnimationActive={false} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </section>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <section className="luxury-card rounded-2xl p-6">
              <div className="mb-4">
                <h2 className="font-display text-lg font-bold text-[#141C24]">Daily Tasks Planned vs. Completed</h2>
                <p className="text-xs text-[#727983]">How achievable your daily scope stayed over time</p>
              </div>
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                  <BarChart data={chartRows} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E6DFD3" vertical={false} />
                    <XAxis dataKey="dateLabel" tick={{ fill: '#727983', fontSize: 11 }} axisLine={false} tickLine={false} />
                    <YAxis tick={{ fill: '#727983', fontSize: 11 }} axisLine={false} tickLine={false} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#ffffff',
                        borderColor: '#E6DFD3',
                        borderRadius: '10px',
                        fontSize: '12px',
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: '12px' }} />
                    <Bar dataKey="tasksPlanned" name="Planned" fill="#D5CCB9" radius={[5, 5, 0, 0]} isAnimationActive={false} />
                    <Bar dataKey="tasksCompleted" name="Completed" fill="#132030" radius={[5, 5, 0, 0]} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </section>

            <section className="luxury-card rounded-2xl p-6">
              <div className="mb-4">
                <h2 className="font-display text-lg font-bold text-[#141C24]">Energy &amp; Stress Balance</h2>
                <p className="text-xs text-[#727983]">Self-reported 1–10 ratings across recent entries</p>
              </div>
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                  <LineChart data={chartRows} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E6DFD3" vertical={false} />
                    <XAxis dataKey="dateLabel" tick={{ fill: '#727983', fontSize: 11 }} axisLine={false} tickLine={false} />
                    <YAxis domain={[0, 10]} tick={{ fill: '#727983', fontSize: 11 }} axisLine={false} tickLine={false} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#ffffff',
                        borderColor: '#E6DFD3',
                        borderRadius: '10px',
                        fontSize: '12px',
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: '12px' }} />
                    <Line type="monotone" dataKey="energy" name="Energy (1-10)" stroke="#0D5C54" strokeWidth={2.5} dot={{ r: 2.5 }} isAnimationActive={false} />
                    <Line type="monotone" dataKey="stress" name="Stress (1-10)" stroke="#B4833E" strokeWidth={2} dot={{ r: 2.5 }} isAnimationActive={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </section>
          </div>
        </>
      )}
    </div>
  );
};
