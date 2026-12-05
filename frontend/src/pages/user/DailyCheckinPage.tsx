import React, { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  CheckCircle2,
  Moon,
  Clock,
  Smartphone,
  Smile,
  Coffee,
  ArrowRight,
  AlertCircle,
  Minus,
  Plus,
} from 'lucide-react';
import { api, ApiClientError } from '../../services/api';
import type { TelemetryRecord } from '../../types/api';

const MOOD_OPTIONS = [
  'Focused',
  'Calm',
  'Energized',
  'Steady',
  'Neutral',
  'Tired',
  'Distracted',
  'Stressed',
];

const SLEEP_QUALITY_LABELS: Record<number, string> = {
  1: 'Very restless',
  2: 'Light',
  3: 'Okay',
  4: 'Good',
  5: 'Very restful',
};

const DISTRACTION_CHIPS = [
  'Notifications',
  'Meetings',
  'Context switching',
  'Late evening screens',
  'Fatigue',
];

const todayIsoDate = (): string => {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
};

export const DailyCheckinPage: React.FC = () => {
  const [searchParams] = useSearchParams();
  const requestedDate = searchParams.get('date') || todayIsoDate();

  const [selectedDate, setSelectedDate] = useState<string>(requestedDate);
  const [existingEntry, setExistingEntry] = useState<TelemetryRecord | null>(null);
  const [loadingExisting, setLoadingExisting] = useState<boolean>(true);

  const [sleepHours, setSleepHours] = useState<number>(7.5);
  const [sleepQuality, setSleepQuality] = useState<number | null>(4);
  const [energyLevel, setEnergyLevel] = useState<number | null>(7);
  const [focusHours, setFocusHours] = useState<number>(4.5);
  const [screenTimeHours, setScreenTimeHours] = useState<number>(6.5);
  const [tasksPlanned, setTasksPlanned] = useState<number>(5);
  const [tasksCompleted, setTasksCompleted] = useState<number>(4);
  const [stressLevel, setStressLevel] = useState<number | null>(4);
  const [moodLabel, setMoodLabel] = useState<string | null>('Calm');
  const [breaksCount, setBreaksCount] = useState<number | null>(3);
  const [distractions, setDistractions] = useState<string>('');
  const [notes, setNotes] = useState<string>('');

  const [submitting, setSubmitting] = useState<boolean>(false);
  const [savedRecord, setSavedRecord] = useState<TelemetryRecord | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const loadForDate = async () => {
      setLoadingExisting(true);
      setError(null);
      setSavedRecord(null);
      try {
        const res = await api.getTodayCheckinStatus(selectedDate);
        if (!active) return;
        if (res.checked_in && res.entry) {
          const e = res.entry;
          setExistingEntry(e);
          setSleepHours(e.sleep_hours);
          setSleepQuality(e.sleep_quality ?? null);
          setEnergyLevel(e.energy_level ?? (e.mood_score ? e.mood_score * 2 : null));
          setFocusHours(e.focus_duration_hours);
          setScreenTimeHours(e.screen_time_hours);
          setTasksPlanned(Math.max(1, e.tasks_planned));
          setTasksCompleted(Math.min(e.tasks_completed, Math.max(1, e.tasks_planned)));
          setStressLevel(e.stress_level_10 ?? (e.perceived_stress ? e.perceived_stress * 2 : null));
          setMoodLabel(e.mood_label ?? null);
          setBreaksCount(e.breaks_count ?? null);
          setDistractions(e.distractions || '');
          setNotes(e.notes || '');
        } else {
          setExistingEntry(null);
        }
      } catch {
        if (active) setExistingEntry(null);
      } finally {
        if (active) setLoadingExisting(false);
      }
    };
    loadForDate();
    return () => {
      active = false;
    };
  }, [selectedDate]);

  const handleTasksPlannedChange = (nextPlanned: number) => {
    const clamped = Math.max(1, Math.min(30, nextPlanned));
    setTasksPlanned(clamped);
    if (tasksCompleted > clamped) {
      setTasksCompleted(clamped);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);

    const payload = {
      record_date: selectedDate,
      sleep_hours: sleepHours,
      sleep_quality: sleepQuality,
      energy_level: energyLevel,
      focus_hours: focusHours,
      screen_time_hours: screenTimeHours,
      tasks_planned: tasksPlanned,
      tasks_completed: Math.min(tasksCompleted, tasksPlanned),
      stress_level: stressLevel,
      mood_label: moodLabel,
      breaks_count: breaksCount,
      distractions: distractions.trim() || null,
      notes: notes.trim() || null,
    };

    try {
      const saved = existingEntry
        ? await api.updateDailyCheckin(selectedDate, payload)
        : await api.submitDailyCheckin(payload);
      setExistingEntry(saved);
      setSavedRecord(saved);
    } catch (err: unknown) {
      if (err instanceof ApiClientError) {
        setError(err.message || 'Could not save check-in.');
      } else {
        setError('Unable to reach server. Please try again.');
      }
    } finally {
      setSubmitting(false);
    }
  };

  if (savedRecord) {
    return (
      <div className="max-w-2xl mx-auto py-8">
        <div className="bg-white rounded-3xl border border-stone-200 p-8 text-center space-y-5 shadow-2xs">
          <div className="w-12 h-12 rounded-2xl bg-emerald-50 text-emerald-700 flex items-center justify-center mx-auto">
            <CheckCircle2 className="w-6 h-6" />
          </div>
          <div className="space-y-1.5">
            <h1 className="text-2xl font-bold text-stone-900">Check-in saved for {savedRecord.record_date}</h1>
            <p className="text-sm text-stone-600">
              Your reflection has been added to your personal journal and patterns are updated.
            </p>
          </div>
          <div className="grid grid-cols-3 gap-3 text-left bg-[#FAF8F5] rounded-2xl p-4 border border-stone-200/80 text-xs">
            <div>
              <span className="text-stone-500 block">Sleep</span>
              <span className="font-bold text-stone-900 text-sm">{savedRecord.sleep_hours.toFixed(1)}h</span>
            </div>
            <div>
              <span className="text-stone-500 block">Deep focus</span>
              <span className="font-bold text-stone-900 text-sm">{savedRecord.focus_duration_hours.toFixed(1)}h</span>
            </div>
            <div>
              <span className="text-stone-500 block">Tasks done</span>
              <span className="font-bold text-stone-900 text-sm">
                {savedRecord.tasks_completed}/{savedRecord.tasks_planned}
              </span>
            </div>
          </div>
          <div className="flex flex-col sm:flex-row items-center justify-center gap-3 pt-2">
            <Link
              to="/app"
              className="w-full sm:w-auto inline-flex items-center justify-center px-6 py-2.5 rounded-full text-sm font-semibold text-white bg-teal-700 hover:bg-teal-800 transition-colors"
            >
              Back to My Day
              <ArrowRight className="w-4 h-4 ml-1.5" />
            </Link>
            <button
              type="button"
              onClick={() => setSavedRecord(null)}
              className="w-full sm:w-auto px-5 py-2.5 rounded-full text-sm font-semibold text-stone-700 bg-stone-100 hover:bg-stone-200 transition-colors"
            >
              Edit entry again
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-3xl mx-auto space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#8A6228] mb-1">
            Evening Journal
          </p>
          <h1 className="font-display text-3xl sm:text-4xl font-bold text-[#141C24] tracking-tight">
            {existingEntry ? 'Update Daily Check-in' : 'Daily Check-in'}
          </h1>
          <p className="mt-1.5 text-sm text-[#4E5661]">
            Take two quiet minutes to reflect on how today felt and what shaped your focus.
          </p>
        </div>

        <div>
          <label htmlFor="checkin-date" className="block text-[11px] font-semibold text-stone-500 mb-1">
            Date
          </label>
          <input
            id="checkin-date"
            type="date"
            value={selectedDate}
            max={todayIsoDate()}
            onChange={(e) => setSelectedDate(e.target.value)}
            className="px-3 py-1.5 rounded-xl border border-stone-300 bg-white text-sm text-stone-900 focus:outline-none focus:ring-2 focus:ring-teal-600/20 focus:border-teal-700"
          />
        </div>
      </div>

      {existingEntry && !loadingExisting && (
        <div className="rounded-2xl bg-teal-50/80 border border-teal-200 px-4 py-3 text-xs text-teal-900 flex items-center space-x-2">
          <CheckCircle2 className="w-4 h-4 text-teal-700 shrink-0" />
          <span>
            You already have an entry for <strong>{selectedDate}</strong>
            {existingEntry.data_source === 'synthetic_demo' ? ' (Sample Data)' : ''}. Saving updates
            this day as your personal check-in.
          </span>
        </div>
      )}

      {error && (
        <div className="rounded-2xl bg-rose-50 border border-rose-200 px-4 py-3 text-sm text-rose-800 flex items-center space-x-2">
          <AlertCircle className="w-4 h-4 text-rose-600 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-5">
        {/* Section 1: Sleep & Energy */}
        <section className="bg-white rounded-3xl border border-stone-200 p-6 space-y-5 shadow-2xs">
          <div className="flex items-center space-x-2 text-sm font-bold text-stone-900">
            <Moon className="w-4 h-4 text-teal-700" />
            <span>Sleep & Morning Energy</span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-6">
            <div>
              <div className="flex justify-between text-xs font-semibold text-stone-700 mb-2">
                <label htmlFor="sleep-hours">Hours slept last night</label>
                <span className="text-teal-800">{sleepHours.toFixed(1)} hrs</span>
              </div>
              <input
                id="sleep-hours"
                type="range"
                min="3"
                max="12"
                step="0.5"
                value={sleepHours}
                onChange={(e) => setSleepHours(parseFloat(e.target.value))}
                className="w-full accent-teal-700"
              />
              <div className="flex justify-between text-[11px] text-stone-400 mt-1">
                <span>3h</span>
                <span>7.5h</span>
                <span>12h</span>
              </div>
            </div>

            <div>
              <div className="flex justify-between text-xs font-semibold text-stone-700 mb-2">
                <label htmlFor="energy-level">Overall energy (optional)</label>
                <div className="flex items-center space-x-2">
                  <span className="text-teal-800">
                    {energyLevel !== null ? `${energyLevel} / 10` : 'Skipped'}
                  </span>
                  <button
                    type="button"
                    onClick={() => setEnergyLevel((v) => (v === null ? 7 : null))}
                    className="text-[11px] font-medium text-stone-500 hover:text-stone-900 underline"
                  >
                    {energyLevel === null ? 'Include' : 'Skip'}
                  </button>
                </div>
              </div>
              {energyLevel !== null ? (
                <>
                  <input
                    id="energy-level"
                    type="range"
                    min="1"
                    max="10"
                    step="1"
                    value={energyLevel}
                    onChange={(e) => setEnergyLevel(parseInt(e.target.value, 10))}
                    className="w-full accent-teal-700"
                  />
                  <div className="flex justify-between text-[11px] text-stone-400 mt-1">
                    <span>Drained</span>
                    <span>Balanced</span>
                    <span>Charged</span>
                  </div>
                </>
              ) : (
                <p className="text-xs text-stone-400 italic py-2">
                  Skipped for today — left blank without adding placeholder scores.
                </p>
              )}
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between mb-2">
              <span className="block text-xs font-semibold text-stone-700">Sleep quality (optional)</span>
              <button
                type="button"
                onClick={() => setSleepQuality((v) => (v === null ? 4 : null))}
                className="text-[11px] font-medium text-stone-500 hover:text-stone-900 underline"
              >
                {sleepQuality === null ? 'Include' : 'Skip'}
              </button>
            </div>
            {sleepQuality !== null ? (
              <div className="flex flex-wrap gap-2">
                {[1, 2, 3, 4, 5].map((rating) => (
                  <button
                    key={rating}
                    type="button"
                    onClick={() => setSleepQuality(rating)}
                    className={`px-3.5 py-2 rounded-xl text-xs font-medium border transition-colors ${
                      sleepQuality === rating
                        ? 'bg-teal-700 text-white border-teal-700'
                        : 'bg-[#FAF8F5] text-stone-700 border-stone-200 hover:bg-stone-100'
                    }`}
                  >
                    {rating} · {SLEEP_QUALITY_LABELS[rating]}
                  </button>
                ))}
              </div>
            ) : (
              <p className="text-xs text-stone-400 italic">Sleep quality skipped for this entry.</p>
            )}
          </div>
        </section>

        {/* Section 2: Focus, Screen Time & Tasks */}
        <section className="bg-white rounded-3xl border border-stone-200 p-6 space-y-5 shadow-2xs">
          <div className="flex items-center space-x-2 text-sm font-bold text-stone-900">
            <Clock className="w-4 h-4 text-teal-700" />
            <span>Focus, Screen Time & Tasks</span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-6">
            <div>
              <div className="flex justify-between text-xs font-semibold text-stone-700 mb-2">
                <label htmlFor="focus-hours">Focused work hours</label>
                <span className="text-teal-800">{focusHours.toFixed(1)} hrs</span>
              </div>
              <input
                id="focus-hours"
                type="range"
                min="0"
                max="12"
                step="0.5"
                value={focusHours}
                onChange={(e) => setFocusHours(parseFloat(e.target.value))}
                className="w-full accent-teal-700"
              />
            </div>

            <div>
              <div className="flex justify-between text-xs font-semibold text-stone-700 mb-2">
                <label htmlFor="screen-time" className="inline-flex items-center space-x-1">
                  <Smartphone className="w-3.5 h-3.5 text-stone-500" />
                  <span>Total screen time</span>
                </label>
                <span className="text-teal-800">{screenTimeHours.toFixed(1)} hrs</span>
              </div>
              <input
                id="screen-time"
                type="range"
                min="0.5"
                max="16"
                step="0.5"
                value={screenTimeHours}
                onChange={(e) => setScreenTimeHours(parseFloat(e.target.value))}
                className="w-full accent-teal-700"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 pt-1">
            <div className="p-4 rounded-2xl bg-[#FAF8F5] border border-stone-200/80">
              <span className="block text-xs font-semibold text-stone-700 mb-2">Tasks planned</span>
              <div className="flex items-center justify-between">
                <button
                  type="button"
                  onClick={() => handleTasksPlannedChange(tasksPlanned - 1)}
                  className="p-2 rounded-lg bg-white border border-stone-200 text-stone-700 hover:bg-stone-100"
                  aria-label="Decrease planned tasks"
                >
                  <Minus className="w-3.5 h-3.5" />
                </button>
                <span className="text-lg font-bold text-stone-900">{tasksPlanned}</span>
                <button
                  type="button"
                  onClick={() => handleTasksPlannedChange(tasksPlanned + 1)}
                  className="p-2 rounded-lg bg-white border border-stone-200 text-stone-700 hover:bg-stone-100"
                  aria-label="Increase planned tasks"
                >
                  <Plus className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>

            <div className="p-4 rounded-2xl bg-[#FAF8F5] border border-stone-200/80">
              <span className="block text-xs font-semibold text-stone-700 mb-2">Tasks completed</span>
              <div className="flex items-center justify-between">
                <button
                  type="button"
                  onClick={() => setTasksCompleted((v) => Math.max(0, v - 1))}
                  className="p-2 rounded-lg bg-white border border-stone-200 text-stone-700 hover:bg-stone-100"
                  aria-label="Decrease completed tasks"
                >
                  <Minus className="w-3.5 h-3.5" />
                </button>
                <span className="text-lg font-bold text-stone-900">{tasksCompleted}</span>
                <button
                  type="button"
                  onClick={() => setTasksCompleted((v) => Math.min(tasksPlanned, v + 1))}
                  className="p-2 rounded-lg bg-white border border-stone-200 text-stone-700 hover:bg-stone-100"
                  aria-label="Increase completed tasks"
                >
                  <Plus className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>

            <div className="p-4 rounded-2xl bg-[#FAF8F5] border border-stone-200/80">
              <div className="flex items-center justify-between mb-2">
                <span className="flex items-center space-x-1 text-xs font-semibold text-stone-700">
                  <Coffee className="w-3.5 h-3.5 text-stone-500" />
                  <span>Breaks (opt.)</span>
                </span>
                <button
                  type="button"
                  onClick={() => setBreaksCount((v) => (v === null ? 2 : null))}
                  className="text-[11px] font-medium text-stone-500 hover:text-stone-900 underline"
                >
                  {breaksCount === null ? 'Include' : 'Skip'}
                </button>
              </div>
              {breaksCount !== null ? (
                <div className="flex items-center justify-between">
                  <button
                    type="button"
                    onClick={() => setBreaksCount((v) => Math.max(0, (v ?? 0) - 1))}
                    className="p-2 rounded-lg bg-white border border-stone-200 text-stone-700 hover:bg-stone-100"
                    aria-label="Decrease breaks"
                  >
                    <Minus className="w-3.5 h-3.5" />
                  </button>
                  <span className="text-lg font-bold text-stone-900">{breaksCount}</span>
                  <button
                    type="button"
                    onClick={() => setBreaksCount((v) => Math.min(20, (v ?? 0) + 1))}
                    className="p-2 rounded-lg bg-white border border-stone-200 text-stone-700 hover:bg-stone-100"
                    aria-label="Increase breaks"
                  >
                    <Plus className="w-3.5 h-3.5" />
                  </button>
                </div>
              ) : (
                <p className="text-xs text-stone-400 italic py-1.5">Skipped</p>
              )}
            </div>
          </div>
        </section>

        {/* Section 3: Mood, Stress & Reflection */}
        <section className="bg-white rounded-3xl border border-stone-200 p-6 space-y-5 shadow-2xs">
          <div className="flex items-center space-x-2 text-sm font-bold text-stone-900">
            <Smile className="w-4 h-4 text-teal-700" />
            <span>Mood, Stress & Reflection</span>
          </div>

          <div>
            <div className="flex justify-between text-xs font-semibold text-stone-700 mb-2">
              <label htmlFor="stress-level">End-of-day stress (optional)</label>
              <div className="flex items-center space-x-2">
                <span className="text-stone-800">
                  {stressLevel !== null ? `${stressLevel} / 10` : 'Skipped'}
                </span>
                <button
                  type="button"
                  onClick={() => setStressLevel((v) => (v === null ? 4 : null))}
                  className="text-[11px] font-medium text-stone-500 hover:text-stone-900 underline"
                >
                  {stressLevel === null ? 'Include' : 'Skip'}
                </button>
              </div>
            </div>
            {stressLevel !== null ? (
              <>
                <input
                  id="stress-level"
                  type="range"
                  min="1"
                  max="10"
                  step="1"
                  value={stressLevel}
                  onChange={(e) => setStressLevel(parseInt(e.target.value, 10))}
                  className="w-full accent-teal-700"
                />
                <div className="flex justify-between text-[11px] text-stone-400 mt-1">
                  <span>Calm & easy</span>
                  <span>Manageable</span>
                  <span>Stretched thin</span>
                </div>
              </>
            ) : (
              <p className="text-xs text-stone-400 italic py-1">Stress skipped for this check-in.</p>
            )}
          </div>

          <div>
            <div className="flex items-center justify-between mb-2">
              <span className="block text-xs font-semibold text-stone-700">Overall mood (optional)</span>
              <button
                type="button"
                onClick={() => setMoodLabel((v) => (v === null ? 'Calm' : null))}
                className="text-[11px] font-medium text-stone-500 hover:text-stone-900 underline"
              >
                {moodLabel === null ? 'Include' : 'Skip'}
              </button>
            </div>
            {moodLabel !== null ? (
              <div className="flex flex-wrap gap-2">
                {MOOD_OPTIONS.map((mood) => (
                  <button
                    key={mood}
                    type="button"
                    onClick={() => setMoodLabel(mood)}
                    className={`px-3.5 py-1.5 rounded-full text-xs font-medium border transition-colors ${
                      moodLabel === mood
                        ? 'bg-teal-700 text-white border-teal-700'
                        : 'bg-[#FAF8F5] text-stone-700 border-stone-200 hover:bg-stone-100'
                    }`}
                  >
                    {mood}
                  </button>
                ))}
              </div>
            ) : (
              <p className="text-xs text-stone-400 italic">Mood skipped for this check-in.</p>
            )}
          </div>

          <div>
            <label htmlFor="distractions" className="block text-xs font-semibold text-stone-700 mb-2">
              Main distractions (optional)
            </label>
            <div className="flex flex-wrap gap-1.5 mb-2">
              {DISTRACTION_CHIPS.map((chip) => (
                <button
                  key={chip}
                  type="button"
                  onClick={() => setDistractions(chip)}
                  className={`px-2.5 py-1 rounded-full text-[11px] border transition-colors ${
                    distractions === chip
                      ? 'bg-stone-800 text-white border-stone-800'
                      : 'bg-stone-100 text-stone-600 border-stone-200 hover:bg-stone-200'
                  }`}
                >
                  {chip}
                </button>
              ))}
            </div>
            <input
              id="distractions"
              type="text"
              value={distractions}
              onChange={(e) => setDistractions(e.target.value)}
              placeholder="e.g., Afternoon Slack pings or unexpected errands"
              className="w-full px-3.5 py-2.5 rounded-xl bg-[#FAF8F5] border border-stone-300 text-sm text-stone-900 placeholder-stone-400 focus:outline-none focus:ring-2 focus:ring-teal-600/20 focus:border-teal-700"
            />
          </div>

          <div>
            <label htmlFor="notes" className="block text-xs font-semibold text-stone-700 mb-1.5">
              Quick note (optional)
            </label>
            <textarea
              id="notes"
              rows={3}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Anything worth remembering about today?"
              className="w-full px-3.5 py-2.5 rounded-xl bg-[#FAF8F5] border border-stone-300 text-sm text-stone-900 placeholder-stone-400 focus:outline-none focus:ring-2 focus:ring-teal-600/20 focus:border-teal-700"
            />
          </div>
        </section>

        <div className="rounded-2xl bg-[#FAF8F5] border border-stone-200/90 px-4 py-3 text-xs text-stone-600 leading-relaxed">
          <span className="font-semibold text-stone-800">How your check-in is used: </span>
          Saved strictly as your personal user-reported entry for {selectedDate} (one entry per day; re-saving updates it without duplicates). Shared baseline models are applied dynamically and never retrained on your private notes.
        </div>

        <div className="flex items-center justify-end space-x-3 pt-2">
          <Link
            to="/app"
            className="px-5 py-2.5 rounded-full text-sm font-medium text-stone-600 hover:text-stone-900 transition-colors"
          >
            Cancel
          </Link>
          <button
            type="submit"
            disabled={submitting || loadingExisting}
            className="inline-flex items-center px-7 py-3 rounded-full text-sm font-semibold text-white bg-teal-700 hover:bg-teal-800 shadow-xs transition-colors disabled:opacity-50"
          >
            {submitting
              ? 'Saving...'
              : existingEntry
              ? 'Save updated check-in'
              : 'Save daily check-in'}
          </button>
        </div>
      </form>
    </div>
  );
};
