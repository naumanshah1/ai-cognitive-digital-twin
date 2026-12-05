import React, { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  Compass,
  Clock,
  Moon,
  BatteryCharging,
  Smartphone,
  ShieldCheck,
  TrendingUp,
  AlertCircle,
  Sliders,
  MessageSquare,
  CheckSquare,
  Sparkles,
  Info,
} from 'lucide-react';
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
import { api, ApiClientError } from '../../services/api';
import { useOptionalDemo } from '../../context/DemoContext';
import type { UserBehaviouralAnalysisResponse } from '../../types/api';

const WINDOW_OPTIONS = [
  { label: '14 days', days: 14 },
  { label: '30 days', days: 30 },
  { label: '60 days', days: 60 },
];

const shortDate = (iso: string): string => {
  const d = new Date(`${iso}T12:00:00`);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric' }).format(d);
};

export const UserBehaviouralInsightsPage: React.FC = () => {
  const navigate = useNavigate();
  const { sourceFilter } = useOptionalDemo();
  const [days, setDays] = useState<number>(30);
  const [data, setData] = useState<UserBehaviouralAnalysisResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const loadAnalysis = async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await api.getUserBehaviouralInsights(days, sourceFilter);
        if (active) setData(res);
      } catch (err: unknown) {
        if (!active) return;
        setError(err instanceof ApiClientError ? err.message : 'Unable to load behavioural analysis.');
      } finally {
        if (active) setLoading(false);
      }
    };
    loadAnalysis();
    return () => {
      active = false;
    };
  }, [days, sourceFilter]);

  const openWhatIf = (params?: Record<string, number> | null) => {
    navigate('/app/what-if', {
      state: params ? { presetParams: params } : undefined,
    });
  };

  const openAskTwin = (prompt?: string | null) => {
    navigate('/app/ask', {
      state: prompt ? { initialQuestion: prompt } : undefined,
    });
  };

  const chartSeries = (data?.series || []).map((p) => ({
    ...p,
    label: shortDate(p.record_date),
  }));

  return (
    <div className="space-y-7">
      {/* Header Row */}
      <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#8A6228] mb-1">
            Your Behaviour · Your Insights
          </p>
          <h1 className="font-display text-3xl sm:text-4xl font-bold text-[#141C24]">
            Behavioural Insights
          </h1>
          <p className="mt-1.5 text-sm text-[#4E5661] max-w-2xl">
            How your sleep, deep focus, screen exposure, energy, and daily consistency move together across your logged days.
          </p>
        </div>

        <div className="inline-flex bg-white border border-[#E6DFD3] rounded-lg p-1 self-start shadow-2xs">
          {WINDOW_OPTIONS.map((opt) => (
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
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-sm text-rose-800 flex items-center space-x-2">
          <AlertCircle className="w-4 h-4 text-rose-600 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {loading ? (
        <div className="py-20 flex flex-col items-center text-[#4E5661] text-sm">
          <div className="w-7 h-7 border-2 border-[#0D5C54]/25 border-t-[#0D5C54] rounded-full animate-spin mb-3" />
          <span>Analysing your recent habits...</span>
        </div>
      ) : !data?.has_sufficient_data ? (
        <div className="luxury-card rounded-2xl p-8 sm:p-10 text-center space-y-5">
          <div className="w-12 h-12 rounded-xl bg-[#FAF3E3] text-[#8A6228] flex items-center justify-center mx-auto border border-[#E3C284]">
            <Compass className="w-6 h-6" />
          </div>
          <div className="max-w-lg mx-auto space-y-2">
            <h2 className="font-display text-2xl font-bold text-[#141C24]">
              {(data?.records_analyzed ?? 0) === 0
                ? 'Your personal insights will appear as you log your daily activity'
                : 'Your productivity trends are building'}
            </h2>
            <p className="text-sm text-[#4E5661] leading-relaxed">
              {(data?.records_analyzed ?? 0) === 0
                ? 'Start with your first daily check-in. Personal Behavioural Insights unlock after 5 logged days.'
                : `More observations will help identify meaningful patterns. ${data?.summary_headline || ''}`}
            </p>
          </div>
          <div className="max-w-xs mx-auto">
            <div className="flex justify-between text-xs font-medium text-[#4E5661] mb-1.5 tabular-nums">
              <span>Logged days</span>
              <span>
                {data?.records_analyzed ?? 0} / {data?.minimum_required ?? 5}
              </span>
            </div>
            <div className="h-2 rounded-full bg-[#EFE9DD] overflow-hidden">
              <div
                className="h-full bg-[#0D5C54] rounded-full transition-all"
                style={{
                  width: `${Math.min(
                    100,
                    Math.round(
                      ((data?.records_analyzed ?? 0) / Math.max(1, data?.minimum_required ?? 5)) * 100
                    )
                  )}%`,
                }}
              />
            </div>
          </div>
          <Link
            to="/app/checkin"
            className="inline-flex items-center px-6 py-2.5 rounded-lg text-sm font-semibold text-white bg-[#0D5C54] hover:bg-[#094740] transition-colors"
          >
            <CheckSquare className="w-4 h-4 mr-2" />
            <span>Complete Today&apos;s Check-in</span>
          </Link>
        </div>
      ) : (
        <>
          {/* Editorial Summary Header Band */}
          <section className="rounded-2xl bg-[#132030] text-[#FBF9F5] p-6 sm:p-8 border border-[#243449] shadow-sm space-y-4">
            <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
              <div className="space-y-1.5">
                <span className="inline-block text-[11px] font-semibold uppercase tracking-[0.14em] text-[#E3C284]">
                  Period reviewed · {data.evidence_period_label}
                </span>
                <p className="font-display text-xl sm:text-2xl font-semibold leading-snug text-white">
                  {data.summary_headline}
                </p>
              </div>
              <div className="flex flex-wrap gap-2 shrink-0">
                <button
                  type="button"
                  onClick={() => openWhatIf(data.focus_analysis?.what_if_params)}
                  className="inline-flex items-center px-4 py-2 rounded-lg text-xs font-semibold bg-[#0D5C54] hover:bg-[#094740] text-white transition-colors"
                >
                  <Sliders className="w-3.5 h-3.5 mr-1.5" />
                  <span>Explore in What If?</span>
                </button>
                <button
                  type="button"
                  onClick={() => openAskTwin('What key patterns stand out in my recent habits?')}
                  className="inline-flex items-center px-4 py-2 rounded-lg text-xs font-semibold bg-white/10 hover:bg-white/15 text-[#FBF9F5] border border-white/15 transition-colors"
                >
                  <MessageSquare className="w-3.5 h-3.5 mr-1.5 text-[#E3C284]" />
                  <span>Discuss with Twin</span>
                </button>
              </div>
            </div>
          </section>

          {/* 1. Focus Analysis + Chart */}
          {data.focus_analysis && (
            <section className="luxury-card rounded-2xl p-6 sm:p-7 space-y-5">
              <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 border-b border-[#E6DFD3]/70 pb-4">
                <div className="flex items-center space-x-2.5">
                  <div className="w-9 h-9 rounded-lg bg-[#0D5C54]/10 text-[#0D5C54] flex items-center justify-center">
                    <Clock className="w-4 h-4" />
                  </div>
                  <div>
                    <h2 className="font-display text-xl font-bold text-[#141C24]">
                      Focus Analysis · {data.focus_analysis.title}
                    </h2>
                    <p className="text-xs text-[#727983]">Evidence: {data.focus_analysis.evidence_period}</p>
                  </div>
                </div>
                {data.focus_analysis.metric_badge && (
                  <span className="px-3 py-1 rounded-full text-xs font-semibold bg-[#F6F2EA] text-[#141C24] border border-[#E6DFD3] self-start sm:self-auto tabular-nums">
                    {data.focus_analysis.metric_badge}
                  </span>
                )}
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
                <div className="lg:col-span-7 h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                    <AreaChart data={chartSeries} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E6DFD3" vertical={false} />
                      <XAxis dataKey="label" tick={{ fill: '#727983', fontSize: 11 }} axisLine={false} tickLine={false} />
                      <YAxis tick={{ fill: '#727983', fontSize: 11 }} axisLine={false} tickLine={false} unit="h" />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#ffffff',
                          borderColor: '#E6DFD3',
                          borderRadius: '10px',
                          fontSize: '12px',
                        }}
                      />
                      <Area
                        type="monotone"
                        dataKey="focus_hours"
                        name="Deep focus (hrs)"
                        stroke="#0D5C54"
                        fill="#0D5C54"
                        fillOpacity={0.14}
                        strokeWidth={2.2}
                        isAnimationActive={false}
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>

                <div className="lg:col-span-5 space-y-3.5 text-sm">
                  <div className="grid grid-cols-3 gap-2.5 text-center">
                    <div className="luxury-surface rounded-xl p-3">
                      <span className="text-[11px] text-[#727983] block">Strong days</span>
                      <span className="text-lg font-bold text-[#0D5C54] tabular-nums">{data.focus_high_days}</span>
                    </div>
                    <div className="luxury-surface rounded-xl p-3">
                      <span className="text-[11px] text-[#727983] block">Light days</span>
                      <span className="text-lg font-bold text-[#8A6228] tabular-nums">{data.focus_low_days}</span>
                    </div>
                    <div className="luxury-surface rounded-xl p-3">
                      <span className="text-[11px] text-[#727983] block">Rhythm</span>
                      <span className="text-xs font-bold text-[#141C24] mt-1 block">
                        {data.focus_consistency_label || 'Logged'}
                      </span>
                    </div>
                  </div>
                  <p className="text-[#141C24] leading-relaxed">{data.focus_analysis.observation}</p>
                  <p className="text-xs text-[#4E5661] leading-relaxed">
                    <span className="font-semibold text-[#141C24]">Why it matters: </span>
                    {data.focus_analysis.why_it_matters}
                  </p>
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <button
                      type="button"
                      onClick={() => openWhatIf(data.focus_analysis?.what_if_params)}
                      className="inline-flex items-center px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#0D5C54]/10 text-[#0D5C54] hover:bg-[#0D5C54]/15 transition-colors"
                    >
                      <Sliders className="w-3.5 h-3.5 mr-1.5" />
                      <span>Test in What If?</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => openAskTwin(data.focus_analysis?.ask_prompt)}
                      className="inline-flex items-center px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#FAF3E3] text-[#5D4118] hover:bg-[#F3E5C8] transition-colors"
                    >
                      <MessageSquare className="w-3.5 h-3.5 mr-1.5" />
                      <span>Ask Twin</span>
                    </button>
                  </div>
                </div>
              </div>
            </section>
          )}

          {/* 2. Sleep & Productivity + 3. Energy & Stress */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {data.sleep_and_productivity && (
              <section className="luxury-card rounded-2xl p-6 space-y-4">
                <div className="flex items-center justify-between border-b border-[#E6DFD3]/70 pb-3.5">
                  <div className="flex items-center space-x-2.5">
                    <div className="w-8 h-8 rounded-lg bg-[#132030]/10 text-[#132030] flex items-center justify-center">
                      <Moon className="w-4 h-4" />
                    </div>
                    <div>
                      <h2 className="font-display text-lg font-bold text-[#141C24]">
                        Sleep &amp; Productivity
                      </h2>
                      <p className="text-[11px] text-[#727983]">{data.sleep_and_productivity.evidence_period}</p>
                    </div>
                  </div>
                  {data.sleep_and_productivity.metric_badge && (
                    <span className="text-xs font-semibold text-[#141C24] bg-[#F6F2EA] px-2.5 py-1 rounded-full border border-[#E6DFD3] tabular-nums">
                      {data.sleep_and_productivity.metric_badge}
                    </span>
                  )}
                </div>

                {data.sleep_groups.length > 0 && (
                  <div className="h-52 w-full">
                    <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                      <BarChart data={data.sleep_groups} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#E6DFD3" vertical={false} />
                        <XAxis dataKey="label" tick={{ fill: '#727983', fontSize: 11 }} axisLine={false} tickLine={false} />
                        <YAxis tick={{ fill: '#727983', fontSize: 11 }} axisLine={false} tickLine={false} />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: '#ffffff',
                            borderColor: '#E6DFD3',
                            borderRadius: '10px',
                            fontSize: '12px',
                          }}
                        />
                        <Legend wrapperStyle={{ fontSize: '11px' }} />
                        <Bar dataKey="avg_productivity_score" name="Avg productivity" fill="#132030" radius={[5, 5, 0, 0]} isAnimationActive={false} />
                        <Bar dataKey="avg_completion_pct" name="Tasks completed %" fill="#0D5C54" radius={[5, 5, 0, 0]} isAnimationActive={false} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}

                <p className="text-sm text-[#141C24] leading-relaxed">
                  {data.sleep_and_productivity.observation}
                </p>
                <p className="text-xs text-[#4E5661] leading-relaxed">
                  {data.sleep_and_productivity.why_it_matters}
                </p>
                <div className="flex flex-wrap gap-2 pt-1">
                  <button
                    type="button"
                    onClick={() => openWhatIf(data.sleep_and_productivity?.what_if_params)}
                    className="inline-flex items-center px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#0D5C54]/10 text-[#0D5C54] hover:bg-[#0D5C54]/15"
                  >
                    <Sliders className="w-3.5 h-3.5 mr-1.5" />
                    <span>Simulate sleep change</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => openAskTwin(data.sleep_and_productivity?.ask_prompt)}
                    className="inline-flex items-center px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#FAF3E3] text-[#5D4118] hover:bg-[#F3E5C8]"
                  >
                    <MessageSquare className="w-3.5 h-3.5 mr-1.5" />
                    <span>Ask Twin</span>
                  </button>
                </div>
              </section>
            )}

            {data.energy_and_stress && (
              <section className="luxury-card rounded-2xl p-6 space-y-4">
                <div className="flex items-center justify-between border-b border-[#E6DFD3]/70 pb-3.5">
                  <div className="flex items-center space-x-2.5">
                    <div className="w-8 h-8 rounded-lg bg-[#FAF3E3] text-[#8A6228] flex items-center justify-center">
                      <BatteryCharging className="w-4 h-4" />
                    </div>
                    <div>
                      <h2 className="font-display text-lg font-bold text-[#141C24]">
                        Energy &amp; Stress
                      </h2>
                      <p className="text-[11px] text-[#727983]">{data.energy_and_stress.evidence_period}</p>
                    </div>
                  </div>
                  {data.energy_and_stress.metric_badge && (
                    <span className="text-xs font-semibold text-[#141C24] bg-[#F6F2EA] px-2.5 py-1 rounded-full border border-[#E6DFD3] tabular-nums">
                      {data.energy_and_stress.metric_badge}
                    </span>
                  )}
                </div>

                <div className="h-52 w-full">
                  <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                    <LineChart data={chartSeries} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E6DFD3" vertical={false} />
                      <XAxis dataKey="label" tick={{ fill: '#727983', fontSize: 11 }} axisLine={false} tickLine={false} />
                      <YAxis domain={[0, 10]} tick={{ fill: '#727983', fontSize: 11 }} axisLine={false} tickLine={false} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#ffffff',
                          borderColor: '#E6DFD3',
                          borderRadius: '10px',
                          fontSize: '12px',
                        }}
                      />
                      <Legend wrapperStyle={{ fontSize: '11px' }} />
                      <Line type="monotone" dataKey="energy_level" name="Energy (1-10)" stroke="#0D5C54" strokeWidth={2.2} dot={false} isAnimationActive={false} />
                      <Line type="monotone" dataKey="stress_level" name="Stress (1-10)" stroke="#B4833E" strokeWidth={2} dot={false} isAnimationActive={false} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>

                <p className="text-sm text-[#141C24] leading-relaxed">
                  {data.energy_and_stress.observation}
                </p>
                <p className="text-xs text-[#4E5661] leading-relaxed">
                  {data.energy_and_stress.why_it_matters}
                </p>
                <div className="pt-1">
                  <button
                    type="button"
                    onClick={() => openAskTwin(data.energy_and_stress?.ask_prompt)}
                    className="inline-flex items-center px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#FAF3E3] text-[#5D4118] hover:bg-[#F3E5C8]"
                  >
                    <MessageSquare className="w-3.5 h-3.5 mr-1.5" />
                    <span>Explore energy triggers with Twin</span>
                  </button>
                </div>
              </section>
            )}
          </div>

          {/* 4. Screen Time & 5. Behavioural Consistency */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            {data.screen_time_analysis && (
              <section className="lg:col-span-7 luxury-card rounded-2xl p-6 space-y-4">
                <div className="flex items-center justify-between border-b border-[#E6DFD3]/70 pb-3.5">
                  <div className="flex items-center space-x-2.5">
                    <div className="w-8 h-8 rounded-lg bg-[#F6F2EA] text-[#141C24] flex items-center justify-center">
                      <Smartphone className="w-4 h-4" />
                    </div>
                    <div>
                      <h2 className="font-display text-lg font-bold text-[#141C24]">
                        Screen-Time &amp; Distractions
                      </h2>
                      <p className="text-[11px] text-[#727983]">{data.screen_time_analysis.evidence_period}</p>
                    </div>
                  </div>
                  {data.screen_time_analysis.metric_badge && (
                    <span className="text-xs font-semibold bg-[#F6F2EA] px-2.5 py-1 rounded-full border border-[#E6DFD3] tabular-nums">
                      {data.screen_time_analysis.metric_badge}
                    </span>
                  )}
                </div>

                <div className="h-44 w-full">
                  <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                    <AreaChart data={chartSeries} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E6DFD3" vertical={false} />
                      <XAxis dataKey="label" tick={{ fill: '#727983', fontSize: 11 }} axisLine={false} tickLine={false} />
                      <YAxis tick={{ fill: '#727983', fontSize: 11 }} axisLine={false} tickLine={false} unit="h" />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#ffffff',
                          borderColor: '#E6DFD3',
                          borderRadius: '10px',
                          fontSize: '12px',
                        }}
                      />
                      <Area
                        type="monotone"
                        dataKey="screen_time_hours"
                        name="Screen time (hrs)"
                        stroke="#B4833E"
                        fill="#B4833E"
                        fillOpacity={0.14}
                        strokeWidth={2}
                        isAnimationActive={false}
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>

                <p className="text-sm text-[#141C24] leading-relaxed">{data.screen_time_analysis.observation}</p>
                {data.top_distractions.length > 0 && (
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-xs font-semibold text-[#727983]">Frequent distractions noted:</span>
                    {data.top_distractions.map((d) => (
                      <span
                        key={d.label}
                        className="px-2.5 py-0.5 rounded-full text-xs bg-[#F6F2EA] text-[#141C24] border border-[#E6DFD3]"
                      >
                        {d.label} ({d.days_count}d)
                      </span>
                    ))}
                  </div>
                )}
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => openWhatIf(data.screen_time_analysis?.what_if_params)}
                    className="inline-flex items-center px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#0D5C54]/10 text-[#0D5C54] hover:bg-[#0D5C54]/15"
                  >
                    <Sliders className="w-3.5 h-3.5 mr-1.5" />
                    <span>Test lighter screen day</span>
                  </button>
                </div>
              </section>
            )}

            {data.behavioural_consistency && (
              <section className="lg:col-span-5 luxury-card rounded-2xl p-6 flex flex-col justify-between space-y-4">
                <div className="space-y-3.5">
                  <div className="flex items-center justify-between border-b border-[#E6DFD3]/70 pb-3.5">
                    <div className="flex items-center space-x-2.5">
                      <div className="w-8 h-8 rounded-lg bg-[#0D5C54]/10 text-[#0D5C54] flex items-center justify-center">
                        <ShieldCheck className="w-4 h-4" />
                      </div>
                      <div>
                        <h2 className="font-display text-lg font-bold text-[#141C24]">
                          Behavioural Consistency
                        </h2>
                        <p className="text-[11px] text-[#727983]">Baseline stability</p>
                      </div>
                    </div>
                    {data.behavioural_consistency.metric_badge && (
                      <span className="text-xs font-semibold bg-[#F6F2EA] px-2.5 py-1 rounded-full border border-[#E6DFD3] tabular-nums">
                        {data.behavioural_consistency.metric_badge}
                      </span>
                    )}
                  </div>
                  <p className="text-sm text-[#141C24] leading-relaxed">
                    {data.behavioural_consistency.observation}
                  </p>
                  <p className="text-xs text-[#4E5661] leading-relaxed">
                    <span className="font-semibold text-[#141C24]">Why it matters: </span>
                    {data.behavioural_consistency.why_it_matters}
                  </p>
                </div>

                <div className="luxury-surface rounded-xl p-3.5 text-xs text-[#141C24]">
                  <span className="font-semibold">Practical anchor: </span>
                  {data.behavioural_consistency.action_suggestion}
                </div>
              </section>
            )}
          </div>

          {/* 6. Personal Strengths & 7. Areas to Improve */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <section className="luxury-card rounded-2xl p-6 space-y-4">
              <div className="flex items-center space-x-2 text-sm font-bold text-[#0D5C54]">
                <Sparkles className="w-4 h-4" />
                <span>Personal Strengths</span>
              </div>
              {data.personal_strengths.length === 0 ? (
                <p className="text-sm text-[#4E5661]">
                  Keep logging daily entries to highlight consistent strengths across longer spans.
                </p>
              ) : (
                <div className="space-y-3.5">
                  {data.personal_strengths.map((s) => (
                    <div key={s.title} className="luxury-surface rounded-xl p-4 space-y-1.5">
                      <h3 className="text-sm font-bold text-[#141C24]">{s.title}</h3>
                      <p className="text-xs text-[#141C24] leading-relaxed">{s.observation}</p>
                      <p className="text-[11px] text-[#4E5661]">{s.action_suggestion}</p>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="luxury-card rounded-2xl p-6 space-y-4">
              <div className="flex items-center space-x-2 text-sm font-bold text-[#8A6228]">
                <TrendingUp className="w-4 h-4" />
                <span>Areas to Improve</span>
              </div>
              {data.areas_to_improve.length === 0 ? (
                <p className="text-sm text-[#4E5661]">
                  No strained habit thresholds stood out in this window — your core habits look balanced.
                </p>
              ) : (
                <div className="space-y-3.5">
                  {data.areas_to_improve.map((a) => (
                    <div key={a.title} className="luxury-surface rounded-xl p-4 space-y-2">
                      <h3 className="text-sm font-bold text-[#141C24]">{a.title}</h3>
                      <p className="text-xs text-[#141C24] leading-relaxed">{a.observation}</p>
                      <p className="text-[11px] text-[#4E5661]">{a.action_suggestion}</p>
                      <div className="flex flex-wrap gap-2 pt-1">
                        {a.what_if_params && (
                          <button
                            type="button"
                            onClick={() => openWhatIf(a.what_if_params)}
                            className="text-[11px] font-semibold text-[#0D5C54] hover:underline"
                          >
                            Try adjustment in What If? →
                          </button>
                        )}
                        {a.ask_prompt && (
                          <button
                            type="button"
                            onClick={() => openAskTwin(a.ask_prompt)}
                            className="text-[11px] font-semibold text-[#8A6228] hover:underline"
                          >
                            Ask Twin →
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>

          {/* 8. Behavioural Changes (Plain-Language Shifts) */}
          <section className="luxury-card rounded-2xl p-6 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 border-b border-[#E6DFD3]/70 pb-3.5">
              <div>
                <h2 className="font-display text-xl font-bold text-[#141C24]">
                  Notable Shifts in Your Routine
                </h2>
                <p className="text-xs text-[#4E5661] mt-0.5">{data.changes_summary}</p>
              </div>
            </div>

            {data.behavioural_changes.length === 0 ? (
              <p className="text-sm text-[#4E5661]">
                Recent habits closely resemble your prior weeks — no abrupt shifts detected.
              </p>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {data.behavioural_changes.map((shift) => (
                  <div key={shift.habit_area} className="luxury-surface rounded-xl p-4 space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-bold text-[#141C24]">{shift.habit_area}</span>
                      {shift.earlier_avg !== null && shift.earlier_avg !== undefined && shift.recent_avg !== null && shift.recent_avg !== undefined && (
                        <span className="text-xs font-semibold px-2.5 py-0.5 rounded-full bg-white border border-[#E6DFD3] text-[#141C24] tabular-nums">
                          {shift.earlier_avg} → {shift.recent_avg} {shift.unit}
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-[#141C24] leading-relaxed">{shift.summary}</p>
                    <p className="text-[11px] text-[#4E5661]">{shift.action_suggestion}</p>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Non-clinical & correlation notice */}
          <div className="luxury-surface rounded-xl px-4 py-3 flex items-start space-x-2.5 text-xs text-[#4E5661]">
            <Info className="w-4 h-4 text-[#0D5C54] shrink-0 mt-0.5" />
            <span>{data.non_clinical_note}</span>
          </div>
        </>
      )}
    </div>
  );
};
