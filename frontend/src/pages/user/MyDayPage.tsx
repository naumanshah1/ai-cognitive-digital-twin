import React, { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  CheckSquare,
  Compass,
  Sliders,
  MessageSquare,
  Lightbulb,
  ArrowRight,
  Moon,
  Clock,
  CheckCircle2,
  BatteryCharging,
  Sparkles,
  CalendarDays,
  Edit3,
  Activity,
} from 'lucide-react';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
} from 'recharts';
import { useAuth } from '../../context/AuthContext';
import { useOptionalDemo } from '../../context/DemoContext';
import { api, ApiClientError } from '../../services/api';
import type {
  DailyCheckinStatusResponse,
  TelemetryInsightsResponse,
  TelemetryRecommendationsResponse,
  TelemetryRecord,
  UserBehaviouralAnalysisResponse,
} from '../../types/api';
import { SampleDataNotice } from '../../components/common/SampleDataNotice';

const getGreeting = (name?: string | null): string => {
  const hour = new Date().getHours();
  const prefix = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';
  const firstName = name?.trim().split(/\s+/)[0] || '';
  return firstName ? `${prefix}, ${firstName}` : prefix;
};

const formatShortDate = (isoDate: string): string => {
  const dt = new Date(`${isoDate}T12:00:00`);
  if (Number.isNaN(dt.getTime())) return isoDate;
  return new Intl.DateTimeFormat('en-US', { weekday: 'short' }).format(dt);
};

export const MyDayPage: React.FC = () => {
  const { user, loadingUser } = useAuth();
  const { sourceFilter } = useOptionalDemo();

  const [todayStatus, setTodayStatus] = useState<DailyCheckinStatusResponse | null>(null);
  const [insights, setInsights] = useState<TelemetryInsightsResponse | null>(null);
  const [analysis, setAnalysis] = useState<UserBehaviouralAnalysisResponse | null>(null);
  const [suggestions, setSuggestions] = useState<TelemetryRecommendationsResponse | null>(null);
  const [recentRecords, setRecentRecords] = useState<TelemetryRecord[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (loadingUser || !user) return;
    let active = true;

    const loadMyDay = async () => {
      setLoading(true);
      setError(null);
      try {
        const [todayRes, insightsRes, analysisRes, recsRes, telRes] = await Promise.all([
          api.getTodayCheckinStatus(),
          api.getTelemetryInsights({ days: 7, source_filter: sourceFilter }),
          api.getUserBehaviouralInsights(14, sourceFilter),
          api.getTelemetryRecommendations({
            monitoring_days: 7,
            reference_days: 14,
            source_filter: sourceFilter,
          }),
          api.getTelemetry({ limit: 7, order: 'desc', source_filter: sourceFilter }),
        ]);
        if (!active) return;
        setTodayStatus(todayRes);
        setInsights(insightsRes);
        setAnalysis(analysisRes);
        setSuggestions(recsRes);
        setRecentRecords([...telRes.items].reverse());
      } catch (err: unknown) {
        if (!active) return;
        setError(err instanceof ApiClientError ? err.message : 'Could not load your daily summary right now.');
      } finally {
        if (active) setLoading(false);
      }
    };

    loadMyDay();
    return () => {
      active = false;
    };
  }, [user, loadingUser, sourceFilter]);

  const weeklyChartData = useMemo(() => {
    return recentRecords.map((r) => ({
      day: formatShortDate(r.record_date),
      focus: Number(r.focus_duration_hours.toFixed(1)),
      sleep: Number(r.sleep_hours.toFixed(1)),
    }));
  }, [recentRecords]);

  const { avgEnergy, avgStress } = useMemo(() => {
    if (!recentRecords.length) return { avgEnergy: null, avgStress: null };
    const eVals = recentRecords.map((r) =>
      r.energy_level !== null && r.energy_level !== undefined
        ? r.energy_level
        : (r.mood_score ?? 3) * 2
    );
    const sVals = recentRecords.map((r) =>
      r.stress_level_10 !== null && r.stress_level_10 !== undefined
        ? r.stress_level_10
        : (r.perceived_stress ?? 3) * 2
    );
    return {
      avgEnergy: (eVals.reduce((a, b) => a + b, 0) / eVals.length).toFixed(1),
      avgStress: (sVals.reduce((a, b) => a + b, 0) / sVals.length).toFixed(1),
    };
  }, [recentRecords]);

  const userCnt = todayStatus?.user_reported_count ?? insights?.user_reported_count ?? 0;
  const synthCnt = todayStatus?.synthetic_demo_count ?? insights?.synthetic_demo_count ?? 0;
  const hasVisibleData = Boolean(insights?.has_data && recentRecords.length > 0);
  const keyInsight = analysis?.focus_analysis ?? analysis?.sleep_and_productivity ?? null;
  const topSuggestion =
    (suggestions?.recommendations || []).find((r) => (r.user_status || 'active') === 'active') ??
    suggestions?.recommendations[0] ??
    null;

  if (loading) {
    return (
      <div className="py-20 flex flex-col items-center justify-center text-[#4E5661] text-sm">
        <div className="w-7 h-7 border-2 border-[#0D5C54]/25 border-t-[#0D5C54] rounded-full animate-spin mb-3" />
        <span>Preparing your daily briefing...</span>
      </div>
    );
  }

  return (
    <div className="space-y-7">
      {/* Executive Welcome Hero + Today's Check-in Card */}
      <section className="rounded-2xl bg-[#132030] text-[#FBF9F5] p-6 sm:p-8 border border-[#243449] shadow-sm space-y-6">
        <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-5">
          <div className="space-y-2">
            <span className="inline-block text-[11px] font-semibold uppercase tracking-[0.16em] text-[#E3C284]">
              Your Day · Personal Workspace
            </span>
            <h1 className="font-display text-3xl sm:text-4xl font-bold tracking-tight text-white">
              {getGreeting(user?.display_name || user?.username)}
            </h1>
            <p className="text-sm text-slate-300 max-w-xl leading-relaxed">
              Review today&apos;s pace, explore what helps your focus stick, and test calm adjustments for tomorrow.
            </p>
          </div>

          {todayStatus?.checked_in && todayStatus.entry ? (
            <div className="rounded-xl bg-white/10 border border-white/15 p-4 sm:min-w-[290px] space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center space-x-1.5 text-xs font-semibold text-emerald-300">
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  <span>Checked in today · {todayStatus.entry.mood_label || 'Logged'}</span>
                </span>
              </div>
              <p className="text-xs text-slate-200 tabular-nums">
                {todayStatus.entry.sleep_hours.toFixed(1)}h sleep ·{' '}
                {todayStatus.entry.focus_duration_hours.toFixed(1)}h focus ·{' '}
                {todayStatus.entry.tasks_completed}/{todayStatus.entry.tasks_planned} tasks
              </p>
              <Link
                to={`/app/checkin?date=${todayStatus.entry.record_date}`}
                className="inline-flex items-center justify-center w-full px-4 py-2 rounded-lg text-xs font-semibold bg-white text-[#132030] hover:bg-[#FBF9F5] transition-colors"
              >
                <Edit3 className="w-3.5 h-3.5 mr-1.5" />
                <span>Edit today&apos;s reflection</span>
              </Link>
            </div>
          ) : (
            <div className="rounded-xl bg-white/10 border border-[#E3C284]/40 p-4 sm:min-w-[290px] space-y-2.5">
              <div className="inline-flex items-center space-x-1.5 text-xs font-semibold text-[#E3C284]">
                <CheckSquare className="w-3.5 h-3.5" />
                <span>2-minute evening reflection</span>
              </div>
              <p className="text-xs text-slate-200">
                Capture today&apos;s sleep, deep focus, screen time, and energy.
              </p>
              <Link
                to="/app/checkin"
                className="inline-flex items-center justify-center w-full px-5 py-2.5 rounded-lg text-xs font-semibold bg-[#0D5C54] hover:bg-[#094740] text-white transition-colors"
              >
                <span>Check in for today</span>
                <ArrowRight className="w-3.5 h-3.5 ml-1.5" />
              </Link>
            </div>
          )}
        </div>

        {/* Prominent 3-Pillar Discovery Bar */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-4 border-t border-white/10">
          <Link
            to="/app/insights"
            className="rounded-xl bg-white/5 hover:bg-white/10 border border-white/10 px-4 py-3 flex items-center justify-between transition-colors group"
          >
            <div className="flex items-center space-x-3">
              <Compass className="w-4 h-4 text-[#E3C284]" />
              <div>
                <p className="text-xs font-semibold text-white">Behavioural Insights</p>
                <p className="text-[11px] text-slate-300">Sleep, focus &amp; habit shifts</p>
              </div>
            </div>
            <ArrowRight className="w-3.5 h-3.5 text-slate-300 group-hover:translate-x-0.5 transition-transform" />
          </Link>

          <Link
            to="/app/what-if"
            className="rounded-xl bg-white/5 hover:bg-white/10 border border-white/10 px-4 py-3 flex items-center justify-between transition-colors group"
          >
            <div className="flex items-center space-x-3">
              <Sliders className="w-4 h-4 text-emerald-300" />
              <div>
                <p className="text-xs font-semibold text-white">What If? Simulation</p>
                <p className="text-[11px] text-slate-300">Test routine adjustments</p>
              </div>
            </div>
            <ArrowRight className="w-3.5 h-3.5 text-slate-300 group-hover:translate-x-0.5 transition-transform" />
          </Link>

          <Link
            to="/app/ask"
            className="rounded-xl bg-white/5 hover:bg-white/10 border border-white/10 px-4 py-3 flex items-center justify-between transition-colors group"
          >
            <div className="flex items-center space-x-3">
              <MessageSquare className="w-4 h-4 text-[#E3C284]" />
              <div>
                <p className="text-xs font-semibold text-white">Ask Your Twin</p>
                <p className="text-[11px] text-slate-300">Conversational guidance</p>
              </div>
            </div>
            <ArrowRight className="w-3.5 h-3.5 text-slate-300 group-hover:translate-x-0.5 transition-transform" />
          </Link>
        </div>
      </section>

      <SampleDataNotice userReportedCount={userCnt} syntheticDemoCount={synthCnt} />

      {error && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-sm text-rose-800">
          {error}
        </div>
      )}

      {!hasVisibleData ? (
        <section className="luxury-card rounded-2xl p-7 sm:p-9 space-y-6">
          <div className="max-w-xl space-y-2">
            <h2 className="font-display text-2xl font-bold text-[#141C24]">
              Your personal space starts here
            </h2>
            <p className="text-sm text-[#4E5661] leading-relaxed">
              Your personal insights will appear as you log your daily activity. Start with your
              first daily check-in above to track sleep, focus, and daily balance.
            </p>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div className="luxury-surface p-4 rounded-xl">
              <p className="text-xs font-semibold text-[#0D5C54]">Step 1 · Today</p>
              <p className="text-sm font-bold text-[#141C24] mt-1">Log your first day</p>
              <p className="text-xs text-[#4E5661] mt-1">
                Quick sliders for sleep, focus, screen time, and energy.
              </p>
            </div>
            <div className="luxury-surface p-4 rounded-xl">
              <p className="text-xs font-semibold text-[#0D5C54]">Step 2 · 5 days</p>
              <p className="text-sm font-bold text-[#141C24] mt-1">Unlock Behavioural Insights</p>
              <p className="text-xs text-[#4E5661] mt-1">
                See how sleep, breaks, and screens correlate with your focus.
              </p>
            </div>
            <div className="luxury-surface p-4 rounded-xl">
              <p className="text-xs font-semibold text-[#0D5C54]">Step 3 · Interactive</p>
              <p className="text-sm font-bold text-[#141C24] mt-1">Simulate &amp; Ask Your Twin</p>
              <p className="text-xs text-[#4E5661] mt-1">
                Test small changes in What If? and ask personal questions in plain English.
              </p>
            </div>
          </div>
        </section>
      ) : (
        <>
          {recentRecords.length < 5 && (
            <div className="rounded-xl bg-[#FAF3E3]/70 border border-[#E3C284]/70 px-4 py-3 text-xs text-[#5D4118] flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
              <span>
                <strong>Your productivity trends are building</strong> ({recentRecords.length}{' '}
                {recentRecords.length === 1 ? 'day' : 'days'} logged). More observations will help
                identify meaningful patterns.
              </span>
              <Link to="/app/checkin" className="font-semibold text-[#0D5C54] hover:underline shrink-0">
                Log another day →
              </Link>
            </div>
          )}

          {/* 4-Column Editorial Metric Strip */}
          <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="luxury-card rounded-2xl p-5">
              <div className="flex items-center justify-between text-[#727983] text-xs font-semibold uppercase tracking-wider">
                <span>Focus &amp; Output</span>
                <Activity className="w-4 h-4 text-[#0D5C54]" aria-hidden="true" />
              </div>
              <p className="font-display text-3xl font-bold text-[#141C24] mt-2 tabular-nums">
                {insights?.summary?.focus_duration_hours !== null &&
                insights?.summary?.focus_duration_hours !== undefined
                  ? `${insights.summary.focus_duration_hours.toFixed(1)}h`
                  : '—'}
              </p>
              <p className="text-xs text-[#4E5661] mt-1 tabular-nums">
                Avg deep focus · Index{' '}
                {insights?.summary?.productivity_score !== null &&
                insights?.summary?.productivity_score !== undefined
                  ? `${insights.summary.productivity_score.toFixed(0)}/100`
                  : '—'}
              </p>
            </div>

            <div className="luxury-card rounded-2xl p-5">
              <div className="flex items-center justify-between text-[#727983] text-xs font-semibold uppercase tracking-wider">
                <span>Sleep (7d avg)</span>
                <Moon className="w-4 h-4 text-[#132030]" aria-hidden="true" />
              </div>
              <p className="font-display text-3xl font-bold text-[#141C24] mt-2 tabular-nums">
                {insights?.summary?.sleep_hours !== null && insights?.summary?.sleep_hours !== undefined
                  ? `${insights.summary.sleep_hours.toFixed(1)}h`
                  : '—'}
              </p>
              <p className="text-xs text-[#4E5661] mt-1">Restorative nightly baseline</p>
            </div>

            <div className="luxury-card rounded-2xl p-5">
              <div className="flex items-center justify-between text-[#727983] text-xs font-semibold uppercase tracking-wider">
                <span>Tasks Done</span>
                <CheckCircle2 className="w-4 h-4 text-[#0D5C54]" aria-hidden="true" />
              </div>
              <p className="font-display text-3xl font-bold text-[#141C24] mt-2 tabular-nums">
                {insights?.summary?.task_completion_rate !== null &&
                insights?.summary?.task_completion_rate !== undefined
                  ? `${Math.round(insights.summary.task_completion_rate * 100)}%`
                  : '—'}
              </p>
              <p className="text-xs text-[#4E5661] mt-1">Follow-through on daily plan</p>
            </div>

            <div className="luxury-card rounded-2xl p-5">
              <div className="flex items-center justify-between text-[#727983] text-xs font-semibold uppercase tracking-wider">
                <span>Energy &amp; Stress</span>
                <BatteryCharging className="w-4 h-4 text-[#B4833E]" aria-hidden="true" />
              </div>
              <p className="font-display text-3xl font-bold text-[#141C24] mt-2 tabular-nums">
                {avgEnergy ? `${avgEnergy}/10` : '—'}
              </p>
              <p className="text-xs text-[#4E5661] mt-1 tabular-nums">
                Energy · Stress avg {avgStress ? `${avgStress}/10` : '—'}
              </p>
            </div>
          </section>

          {/* Chart + Featured Insight & Suggestion */}
          <section className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <div className="lg:col-span-7 luxury-card rounded-2xl p-6">
              <div className="flex items-center justify-between mb-4">
                <div>
                  <h2 className="font-display text-lg font-bold text-[#141C24]">
                    Weekly Progress Overview
                  </h2>
                  <p className="text-xs text-[#727983]">Sleep duration paired with daily deep focus</p>
                </div>
                <div className="flex items-center space-x-3 text-xs font-semibold shrink-0">
                  <Link to="/app/progress" className="text-[#0D5C54] hover:underline whitespace-nowrap">
                    Trends →
                  </Link>
                  <Link
                    to="/app/history"
                    className="inline-flex items-center text-[#4E5661] hover:text-[#141C24] whitespace-nowrap"
                  >
                    <CalendarDays className="w-3.5 h-3.5 mr-1" />
                    <span>History</span>
                  </Link>
                </div>
              </div>
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                  <BarChart data={weeklyChartData} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E6DFD3" vertical={false} />
                    <XAxis dataKey="day" tick={{ fill: '#727983', fontSize: 12 }} axisLine={false} tickLine={false} />
                    <YAxis tick={{ fill: '#727983', fontSize: 12 }} axisLine={false} tickLine={false} unit="h" />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#ffffff',
                        borderColor: '#E6DFD3',
                        borderRadius: '10px',
                        fontSize: '12px',
                      }}
                    />
                    <Bar dataKey="sleep" name="Sleep (hrs)" fill="#C9B28A" radius={[5, 5, 0, 0]} isAnimationActive={false} />
                    <Bar dataKey="focus" name="Deep focus (hrs)" fill="#0D5C54" radius={[5, 5, 0, 0]} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="lg:col-span-5 space-y-5">
              {/* Highlighted Behavioural Insight */}
              <div className="luxury-card rounded-2xl p-6 space-y-3">
                <div className="flex items-center justify-between">
                  <div className="flex items-center space-x-2 text-xs font-bold uppercase tracking-wider text-[#0D5C54]">
                    <Clock className="w-4 h-4" aria-hidden="true" />
                    <span>Key Behavioural Insight</span>
                  </div>
                  <Link to="/app/insights" className="text-xs font-semibold text-[#0D5C54] hover:underline">
                    Full analysis →
                  </Link>
                </div>
                {keyInsight ? (
                  <>
                    <h3 className="font-display text-lg font-bold text-[#141C24]">{keyInsight.title}</h3>
                    <p className="text-sm text-[#4E5661] leading-relaxed">{keyInsight.observation}</p>
                  </>
                ) : (
                  <p className="text-sm text-[#4E5661] leading-relaxed">
                    {analysis?.summary_headline ||
                      'Keep checking in across 5+ days to unlock deeper behavioural insights.'}
                  </p>
                )}
              </div>

              {/* Highlighted Suggestion */}
              <div className="luxury-card rounded-2xl p-6 space-y-3">
                <div className="flex items-center justify-between">
                  <div className="flex items-center space-x-2 text-xs font-bold uppercase tracking-wider text-[#8A6228]">
                    <Lightbulb className="w-4 h-4 text-[#B4833E]" aria-hidden="true" />
                    <span>Recommended Step</span>
                  </div>
                  <Link to="/app/suggestions" className="text-xs font-semibold text-[#0D5C54] hover:underline">
                    All suggestions →
                  </Link>
                </div>
                {topSuggestion ? (
                  <>
                    <h3 className="font-display text-lg font-bold text-[#141C24]">{topSuggestion.title}</h3>
                    <p className="text-sm text-[#4E5661] leading-relaxed">{topSuggestion.proposed_action}</p>
                  </>
                ) : (
                  <div className="flex items-start space-x-2 text-sm text-[#4E5661]">
                    <Sparkles className="w-4 h-4 text-[#0D5C54] mt-0.5 shrink-0" />
                    <span>
                      Your logged days look steady. Explore What If? to preview tomorrow&apos;s possibilities.
                    </span>
                  </div>
                )}
              </div>
            </div>
          </section>
        </>
      )}
    </div>
  );
};
