import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Compass,
  Moon,
  Smartphone,
  Calendar,
  Coffee,
  TrendingUp,
  CheckSquare,
  Info,
} from 'lucide-react';
import { api, ApiClientError } from '../../services/api';
import { useDemo } from '../../context/DemoContext';
import type { PersonalPatternsResponse } from '../../types/api';

const CATEGORY_META: Record<
  string,
  { label: string; badgeClass: string; Icon: React.ComponentType<{ className?: string }> }
> = {
  sleep: {
    label: 'Sleep & Focus',
    badgeClass: 'bg-teal-50 text-teal-800 border-teal-200',
    Icon: Moon,
  },
  screen_time: {
    label: 'Screen Time & Calm',
    badgeClass: 'bg-sky-50 text-sky-800 border-sky-200',
    Icon: Smartphone,
  },
  schedule: {
    label: 'Weekly Rhythm',
    badgeClass: 'bg-emerald-50 text-emerald-800 border-emerald-200',
    Icon: Calendar,
  },
  breaks: {
    label: 'Pacing & Breaks',
    badgeClass: 'bg-amber-50 text-amber-800 border-amber-200',
    Icon: Coffee,
  },
  trend: {
    label: 'Recent Consistency',
    badgeClass: 'bg-stone-100 text-stone-800 border-stone-200',
    Icon: TrendingUp,
  },
};

export const MyPatternsPage: React.FC = () => {
  const { sourceFilter } = useDemo();
  const [data, setData] = useState<PersonalPatternsResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const loadPatterns = async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await api.getPersonalPatterns(sourceFilter);
        if (active) setData(res);
      } catch (err: unknown) {
        if (!active) return;
        setError(err instanceof ApiClientError ? err.message : 'Unable to load your patterns.');
      } finally {
        if (active) setLoading(false);
      }
    };
    loadPatterns();
    return () => {
      active = false;
    };
  }, [sourceFilter]);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl sm:text-3xl font-bold text-stone-900 tracking-tight">
          My Patterns
        </h1>
        <p className="mt-1 text-sm text-stone-600">
          Plain-language connections across your sleep, focus, screen time, and daily energy.
        </p>
      </div>

      {error && (
        <div className="p-4 rounded-2xl bg-rose-50 border border-rose-200 text-sm text-rose-800">
          {error}
        </div>
      )}

      {loading ? (
        <div className="py-16 flex flex-col items-center text-stone-500 text-sm">
          <div className="w-7 h-7 border-2 border-teal-700/30 border-t-teal-700 rounded-full animate-spin mb-3" />
          <span>Looking over your logged days...</span>
        </div>
      ) : !data?.has_sufficient_data ? (
        <div className="bg-white rounded-3xl border border-stone-200 p-8 text-center space-y-5 shadow-2xs">
          <div className="w-12 h-12 rounded-2xl bg-teal-50 text-teal-700 flex items-center justify-center mx-auto">
            <Compass className="w-6 h-6" />
          </div>
          <div className="max-w-md mx-auto space-y-2">
            <h2 className="text-lg font-bold text-stone-900">Patterns unlock after 5 check-ins</h2>
            <p className="text-sm text-stone-600 leading-relaxed">
              {data?.summary_message ||
                'Check in across at least 5 days so recurring habits can stand out reliably.'}
            </p>
          </div>
          <div className="max-w-xs mx-auto">
            <div className="flex justify-between text-xs font-medium text-stone-600 mb-1.5">
              <span>Logged days</span>
              <span>
                {data?.records_analyzed ?? 0} / {data?.minimum_required ?? 5}
              </span>
            </div>
            <div className="h-2 rounded-full bg-stone-100 overflow-hidden">
              <div
                className="h-full bg-teal-700 rounded-full transition-all"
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
            className="inline-flex items-center px-5 py-2.5 rounded-full text-sm font-semibold text-white bg-teal-700 hover:bg-teal-800 transition-colors"
          >
            <CheckSquare className="w-4 h-4 mr-2" />
            <span>Log today&apos;s check-in</span>
          </Link>
        </div>
      ) : (
        <>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            {data.patterns.map((pattern) => {
              const meta = CATEGORY_META[pattern.category] || CATEGORY_META.trend;
              const Icon = meta.Icon;
              return (
                <article
                  key={pattern.pattern_id}
                  className="bg-white rounded-3xl border border-stone-200 p-6 shadow-2xs flex flex-col justify-between space-y-4"
                >
                  <div className="space-y-3">
                    <div className="flex items-center justify-between gap-2">
                      <span
                        className={`inline-flex items-center space-x-1.5 px-3 py-1 rounded-full text-xs font-semibold border ${meta.badgeClass}`}
                      >
                        <Icon className="w-3.5 h-3.5" aria-hidden="true" />
                        <span>{meta.label}</span>
                      </span>
                      {pattern.metric_highlight && (
                        <span className="text-xs font-semibold text-stone-700 bg-stone-100 px-2.5 py-1 rounded-full">
                          {pattern.metric_highlight}
                        </span>
                      )}
                    </div>

                    <h2 className="text-lg font-bold text-stone-900 leading-snug">
                      {pattern.title}
                    </h2>
                    <p className="text-sm text-stone-700 leading-relaxed">{pattern.summary}</p>
                    <p className="text-xs text-stone-600 leading-relaxed">{pattern.detail}</p>
                  </div>

                  <p className="text-[11px] text-stone-500 pt-3 border-t border-stone-100">
                    {pattern.confidence_note}
                  </p>
                </article>
              );
            })}
          </div>

          <div className="rounded-2xl bg-stone-100/80 border border-stone-200 px-4 py-3 flex items-start space-x-2.5 text-xs text-stone-600">
            <Info className="w-4 h-4 text-stone-500 shrink-0 mt-0.5" aria-hidden="true" />
            <span>{data.non_causal_note}</span>
          </div>
        </>
      )}
    </div>
  );
};
