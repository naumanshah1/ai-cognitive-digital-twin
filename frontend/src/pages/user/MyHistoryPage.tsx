import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  CalendarDays,
  CheckSquare,
  Moon,
  Clock,
  Smartphone,
  Edit3,
  X,
  Coffee,
  BatteryCharging,
} from 'lucide-react';
import { api, ApiClientError } from '../../services/api';
import { useDemo } from '../../context/DemoContext';
import type { TelemetryRecord, TelemetrySourceFilter } from '../../types/api';

const formatFullDate = (iso: string): string => {
  const dt = new Date(`${iso}T12:00:00`);
  if (Number.isNaN(dt.getTime())) return iso;
  return new Intl.DateTimeFormat('en-US', {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  }).format(dt);
};

export const MyHistoryPage: React.FC = () => {
  const { sourceFilter } = useDemo();
  const [localFilter, setLocalFilter] = useState<TelemetrySourceFilter>(sourceFilter);
  const [records, setRecords] = useState<TelemetryRecord[]>([]);
  const [selected, setSelected] = useState<TelemetryRecord | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setLocalFilter(sourceFilter);
  }, [sourceFilter]);

  useEffect(() => {
    let active = true;
    const loadHistory = async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await api.getTelemetry({ limit: 60, order: 'desc', source_filter: localFilter });
        if (active) setRecords(res.items);
      } catch (err: unknown) {
        if (!active) return;
        setError(err instanceof ApiClientError ? err.message : 'Unable to load daily history.');
      } finally {
        if (active) setLoading(false);
      }
    };
    loadHistory();
    return () => {
      active = false;
    };
  }, [localFilter]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#8A6228] mb-1">
            Your History · Recorded Archive
          </p>
          <h1 className="font-display text-3xl sm:text-4xl font-bold text-[#141C24] tracking-tight">
            My History
          </h1>
          <p className="mt-1.5 text-sm text-[#4E5661]">
            Browse your logged days, revisit notes, or refine an entry anytime.
          </p>
        </div>

        {(records.some((r) => r.data_source === 'synthetic_demo') || localFilter === 'synthetic_demo') && (
          <div className="inline-flex bg-white border border-stone-200 rounded-full p-1 shadow-2xs self-start">
            {(
              [
                { value: 'all', label: 'All entries' },
                { value: 'user_reported', label: 'My check-ins' },
                { value: 'synthetic_demo', label: 'Sample data' },
              ] as Array<{ value: TelemetrySourceFilter; label: string }>
            ).map((opt) => (
              <button
                key={opt.value}
                type="button"
                onClick={() => setLocalFilter(opt.value)}
                className={`px-3 py-1.5 rounded-full text-xs font-semibold transition-colors ${
                  localFilter === opt.value
                    ? 'bg-teal-700 text-white'
                    : 'text-stone-600 hover:text-stone-900'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        )}
      </div>

      {error && (
        <div className="p-4 rounded-2xl bg-rose-50 border border-rose-200 text-sm text-rose-800">
          {error}
        </div>
      )}

      {loading ? (
        <div className="py-16 flex flex-col items-center text-stone-500 text-sm">
          <div className="w-7 h-7 border-2 border-teal-700/30 border-t-teal-700 rounded-full animate-spin mb-3" />
          <span>Loading journal history...</span>
        </div>
      ) : records.length === 0 ? (
        <div className="bg-white rounded-3xl border border-stone-200 p-8 text-center space-y-4">
          <CalendarDays className="w-8 h-8 text-teal-700 mx-auto" />
          <div className="space-y-1">
            <h2 className="text-lg font-bold text-stone-900">Your personal insights will appear as you log your daily activity</h2>
            <p className="text-sm text-stone-600 max-w-md mx-auto">
              Start with your first daily check-in to record your first personal entry in your journal.
            </p>
          </div>
          <Link
            to="/app/checkin"
            className="inline-flex items-center px-5 py-2.5 rounded-full text-sm font-semibold text-white bg-teal-700 hover:bg-teal-800 transition-colors"
          >
            <CheckSquare className="w-4 h-4 mr-2" />
            <span>Start Daily Check-in</span>
          </Link>
        </div>
      ) : (
        <div className="space-y-3">
          {records.map((rec) => {
            const isSample = rec.data_source === 'synthetic_demo';
            return (
              <button
                key={rec.id}
                type="button"
                onClick={() => setSelected(rec)}
                className="w-full text-left bg-white hover:bg-stone-50/70 rounded-2xl border border-stone-200 p-4 sm:p-5 transition-colors shadow-2xs flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4"
              >
                <div className="space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-bold text-stone-900">
                      {formatFullDate(rec.record_date)}
                    </span>
                    <span
                      className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold border ${
                        isSample
                          ? 'bg-amber-50 text-amber-800 border-amber-200'
                          : 'bg-teal-50 text-teal-800 border-teal-200'
                      }`}
                    >
                      {isSample ? 'Sample Data' : 'Check-in'}
                    </span>
                    {rec.mood_label && (
                      <span className="px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-stone-100 text-stone-700">
                        {rec.mood_label}
                      </span>
                    )}
                  </div>
                  {rec.notes && (
                    <p className="text-xs text-stone-600 line-clamp-1">{rec.notes}</p>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-4 text-xs text-stone-600 shrink-0">
                  <span className="inline-flex items-center space-x-1">
                    <Moon className="w-3.5 h-3.5 text-teal-700" />
                    <span>{rec.sleep_hours.toFixed(1)}h sleep</span>
                  </span>
                  <span className="inline-flex items-center space-x-1">
                    <Clock className="w-3.5 h-3.5 text-teal-700" />
                    <span>{rec.focus_duration_hours.toFixed(1)}h focus</span>
                  </span>
                  <span className="inline-flex items-center space-x-1">
                    <Smartphone className="w-3.5 h-3.5 text-stone-500" />
                    <span>{rec.screen_time_hours.toFixed(1)}h screen</span>
                  </span>
                  <span className="font-semibold text-stone-900">
                    {rec.tasks_completed}/{rec.tasks_planned} tasks
                  </span>
                </div>
              </button>
            );
          })}
        </div>
      )}

      {/* Day Detail Modal */}
      {selected && (
        <div
          className="fixed inset-0 z-50 bg-stone-900/40 backdrop-blur-xs flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-label={`Details for ${selected.record_date}`}
        >
          <div className="bg-white rounded-3xl border border-stone-200 max-w-lg w-full p-6 space-y-5 shadow-lg">
            <div className="flex items-start justify-between">
              <div>
                <div className="flex items-center space-x-2">
                  <h2 className="text-lg font-bold text-stone-900">
                    {formatFullDate(selected.record_date)}
                  </h2>
                  <span
                    className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold border ${
                      selected.data_source === 'synthetic_demo'
                        ? 'bg-amber-50 text-amber-800 border-amber-200'
                        : 'bg-teal-50 text-teal-800 border-teal-200'
                    }`}
                  >
                    {selected.data_source === 'synthetic_demo' ? 'Sample Data' : 'Check-in'}
                  </span>
                </div>
                <p className="text-xs text-stone-500 mt-0.5">
                  Mood: {selected.mood_label || 'Logged'}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelected(null)}
                className="p-1.5 rounded-full text-stone-400 hover:text-stone-700 hover:bg-stone-100"
                aria-label="Close day detail"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
              <div className="p-3 rounded-2xl bg-[#FAF8F5] border border-stone-200/80">
                <span className="text-stone-500 block">Sleep</span>
                <span className="text-sm font-bold text-stone-900">
                  {selected.sleep_hours.toFixed(1)}h (Q{selected.sleep_quality ?? '—'}/5)
                </span>
              </div>
              <div className="p-3 rounded-2xl bg-[#FAF8F5] border border-stone-200/80">
                <span className="text-stone-500 block">Deep focus</span>
                <span className="text-sm font-bold text-stone-900">
                  {selected.focus_duration_hours.toFixed(1)}h
                </span>
              </div>
              <div className="p-3 rounded-2xl bg-[#FAF8F5] border border-stone-200/80">
                <span className="text-stone-500 block">Screen time</span>
                <span className="text-sm font-bold text-stone-900">
                  {selected.screen_time_hours.toFixed(1)}h
                </span>
              </div>
              <div className="p-3 rounded-2xl bg-[#FAF8F5] border border-stone-200/80">
                <span className="text-stone-500 block flex items-center space-x-1">
                  <BatteryCharging className="w-3.5 h-3.5 text-emerald-700" />
                  <span>Energy</span>
                </span>
                <span className="text-sm font-bold text-stone-900">
                  {selected.energy_level ?? (selected.mood_score ? selected.mood_score * 2 : '—')} / 10
                </span>
              </div>
              <div className="p-3 rounded-2xl bg-[#FAF8F5] border border-stone-200/80">
                <span className="text-stone-500 block">Stress</span>
                <span className="text-sm font-bold text-stone-900">
                  {selected.stress_level_10 ?? (selected.perceived_stress ? selected.perceived_stress * 2 : '—')} / 10
                </span>
              </div>
              <div className="p-3 rounded-2xl bg-[#FAF8F5] border border-stone-200/80">
                <span className="text-stone-500 block flex items-center space-x-1">
                  <Coffee className="w-3.5 h-3.5 text-stone-500" />
                  <span>Breaks</span>
                </span>
                <span className="text-sm font-bold text-stone-900">
                  {selected.breaks_count ?? '—'}
                </span>
              </div>
            </div>

            {(selected.distractions || selected.notes) && (
              <div className="space-y-2.5 text-xs bg-stone-50 rounded-2xl p-4 border border-stone-200/80">
                {selected.distractions && (
                  <p className="text-stone-700">
                    <span className="font-semibold text-stone-900">Main distractions: </span>
                    {selected.distractions}
                  </p>
                )}
                {selected.notes && (
                  <p className="text-stone-700">
                    <span className="font-semibold text-stone-900">Note: </span>
                    {selected.notes}
                  </p>
                )}
              </div>
            )}

            <div className="flex items-center justify-end space-x-3 pt-1">
              <button
                type="button"
                onClick={() => setSelected(null)}
                className="px-4 py-2 rounded-full text-xs font-semibold text-stone-600 hover:text-stone-900"
              >
                Close
              </button>
              <Link
                to={`/app/checkin?date=${selected.record_date}`}
                className="inline-flex items-center px-5 py-2 rounded-full text-xs font-semibold text-white bg-teal-700 hover:bg-teal-800 transition-colors"
              >
                <Edit3 className="w-3.5 h-3.5 mr-1.5" />
                <span>Edit this day</span>
              </Link>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
