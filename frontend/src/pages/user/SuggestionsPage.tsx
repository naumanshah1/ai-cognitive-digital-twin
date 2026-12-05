import React, { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  Lightbulb,
  CheckCircle2,
  ArrowRight,
  CheckSquare,
  Sparkles,
  MessageSquare,
  Check,
  X,
  RotateCcw,
} from 'lucide-react';
import { api, ApiClientError } from '../../services/api';
import { useOptionalDemo } from '../../context/DemoContext';
import type { TelemetryRecommendationItem, TelemetryRecommendationsResponse } from '../../types/api';

const PRIORITY_STYLE: Record<string, { label: string; classes: string }> = {
  HIGH: {
    label: 'Worth trying first',
    classes: 'bg-[#0D5C54]/10 text-[#0D5C54] border-[#0D5C54]/20',
  },
  MODERATE: {
    label: 'Helpful adjustment',
    classes: 'bg-[#FAF3E3] text-[#5D4118] border-[#E3C284]',
  },
  NORMAL: {
    label: 'Gentle reminder',
    classes: 'bg-[#F6F2EA] text-[#4E5661] border-[#E6DFD3]',
  },
};

export const SuggestionsPage: React.FC = () => {
  const navigate = useNavigate();
  const { sourceFilter } = useOptionalDemo();
  const [data, setData] = useState<TelemetryRecommendationsResponse | null>(null);
  const [statusFilter, setStatusFilter] = useState<'active' | 'completed' | 'dismissed'>('active');
  const [updatingId, setUpdatingId] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const loadSuggestions = async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await api.getTelemetryRecommendations({
          monitoring_days: 7,
          reference_days: 14,
          source_filter: sourceFilter,
        });
        if (active) setData(res);
      } catch (err: unknown) {
        if (!active) return;
        setError(err instanceof ApiClientError ? err.message : 'Unable to load suggestions.');
      } finally {
        if (active) setLoading(false);
      }
    };
    loadSuggestions();
    return () => {
      active = false;
    };
  }, [sourceFilter]);

  const handleStatusChange = async (
    recId: string,
    nextStatus: 'active' | 'completed' | 'dismissed'
  ) => {
    setUpdatingId(recId);
    try {
      await api.updateSuggestionStatus(recId, nextStatus);
      setData((prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          recommendations: prev.recommendations.map((item) =>
            item.recommendation_id === recId ? { ...item, user_status: nextStatus } : item
          ),
        };
      });
    } catch (err: unknown) {
      setError(
        err instanceof ApiClientError ? err.message : 'Unable to save suggestion status.'
      );
    } finally {
      setUpdatingId(null);
    }
  };

  const handleAskTwinAboutSuggestion = (rec: TelemetryRecommendationItem) => {
    navigate('/app/ask', {
      state: {
        initialQuestion: `Explain why "${rec.title}" came up for my recent routine and how I can apply "${rec.proposed_action}" tomorrow.`,
      },
    });
  };

  const allItems = data?.recommendations || [];
  const filteredItems = allItems.filter((r) => (r.user_status || 'active') === statusFilter);

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#8A6228] mb-1">
            Your Recommendations · Tailored Guidance
          </p>
          <h1 className="font-display text-3xl sm:text-4xl font-bold text-[#141C24]">
            Suggestions
          </h1>
          <p className="mt-1.5 text-sm text-[#4E5661]">
            Practical adjustments grounded in your recent sleep, focus, breaks, and daily task load.
          </p>
        </div>

        <div className="inline-flex bg-white border border-[#E6DFD3] rounded-lg p-1 self-start shadow-2xs">
          {(
            [
              { key: 'active', label: 'To try' },
              { key: 'completed', label: 'Completed' },
              { key: 'dismissed', label: 'Dismissed' },
            ] as const
          ).map((tab) => (
            <button
              key={tab.key}
              type="button"
              onClick={() => setStatusFilter(tab.key)}
              className={`px-3.5 py-1.5 rounded-md text-xs font-semibold transition-colors ${
                statusFilter === tab.key
                  ? 'bg-[#132030] text-white'
                  : 'text-[#4E5661] hover:text-[#141C24]'
              }`}
            >
              {tab.label}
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
          <span>Reviewing your recent week...</span>
        </div>
      ) : !data?.has_data || data.insufficient_data ? (
        <div className="luxury-card rounded-2xl p-8 text-center space-y-4">
          <Lightbulb className="w-8 h-8 text-[#B4833E] mx-auto" />
          <div className="max-w-md mx-auto space-y-1.5">
            <h2 className="font-display text-xl font-bold text-[#141C24]">
              {(data?.observations_in_window ?? 0) === 0
                ? 'Your personal insights will appear as you log your daily activity'
                : 'Your productivity trends are building'}
            </h2>
            <p className="text-sm text-[#4E5661] leading-relaxed">
              {(data?.observations_in_window ?? 0) === 0
                ? `Start with your first daily check-in. Personalized suggestions appear after ${data?.min_monitoring_days ?? 4} recent days.`
                : `You currently have ${data?.observations_in_window ?? 0} recent check-in(s). More observations will help identify meaningful patterns rather than generic advice.`}
            </p>
          </div>
          <Link
            to="/app/checkin"
            className="inline-flex items-center px-5 py-2.5 rounded-lg text-sm font-semibold text-white bg-[#0D5C54] hover:bg-[#094740]"
          >
            <CheckSquare className="w-4 h-4 mr-2" />
            <span>Check in today</span>
          </Link>
        </div>
      ) : allItems.length === 0 ? (
        <div className="luxury-card rounded-2xl p-8 text-center space-y-3">
          <CheckCircle2 className="w-8 h-8 text-[#0D5C54] mx-auto" />
          <h2 className="font-display text-xl font-bold text-[#141C24]">
            Your recent rhythm looks well balanced
          </h2>
          <p className="text-sm text-[#4E5661] max-w-md mx-auto">
            Nothing stood out as strained across your last {data.observations_in_window} logged days. Keep following the pace that has been working for you.
          </p>
        </div>
      ) : filteredItems.length === 0 ? (
        <div className="luxury-card rounded-2xl p-8 text-center space-y-2">
          <p className="font-display text-lg font-bold text-[#141C24]">
            No suggestions in &ldquo;{statusFilter === 'active' ? 'To try' : statusFilter}&rdquo;
          </p>
          <p className="text-xs text-[#727983]">Switch tabs above to inspect other items.</p>
        </div>
      ) : (
        <div className="space-y-4">
          {filteredItems.map((rec) => {
            const pStyle = PRIORITY_STYLE[rec.priority_label] || PRIORITY_STYLE.NORMAL;
            const currentStatus = rec.user_status || 'active';
            const busy = updatingId === rec.recommendation_id;

            return (
              <article
                key={rec.recommendation_id}
                className="luxury-card rounded-2xl p-6 sm:p-7 space-y-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center space-x-2">
                    <span
                      className={`inline-flex items-center space-x-1.5 px-3 py-1 rounded-full text-xs font-semibold border ${pStyle.classes}`}
                    >
                      <Sparkles className="w-3.5 h-3.5" aria-hidden="true" />
                      <span>{pStyle.label}</span>
                    </span>
                    <span className="text-xs font-medium text-[#727983] capitalize">
                      {rec.category.replace(/_/g, ' ')}
                    </span>
                  </div>

                  <div className="flex items-center space-x-2">
                    {currentStatus === 'active' ? (
                      <>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleStatusChange(rec.recommendation_id, 'completed')}
                          className="inline-flex items-center px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#0D5C54]/10 text-[#0D5C54] hover:bg-[#0D5C54]/15 disabled:opacity-50"
                        >
                          <Check className="w-3.5 h-3.5 mr-1" />
                          <span>Mark done</span>
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleStatusChange(rec.recommendation_id, 'dismissed')}
                          className="inline-flex items-center px-3 py-1.5 rounded-lg text-xs font-medium bg-[#F6F2EA] text-[#4E5661] hover:bg-[#EAE3D5] disabled:opacity-50"
                        >
                          <X className="w-3.5 h-3.5 mr-1" />
                          <span>Dismiss</span>
                        </button>
                      </>
                    ) : (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleStatusChange(rec.recommendation_id, 'active')}
                        className="inline-flex items-center px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#F6F2EA] text-[#141C24] hover:bg-[#EAE3D5] disabled:opacity-50"
                      >
                        <RotateCcw className="w-3.5 h-3.5 mr-1" />
                        <span>Move back to active</span>
                      </button>
                    )}
                  </div>
                </div>

                <div>
                  <h2 className="font-display text-xl font-bold text-[#141C24]">{rec.title}</h2>
                  <p className="mt-1.5 text-sm text-[#4E5661] leading-relaxed">{rec.explanation}</p>
                </div>

                <div className="luxury-surface rounded-xl p-4 space-y-1">
                  <p className="text-[11px] font-bold uppercase tracking-wider text-[#0D5C54]">
                    What to try next
                  </p>
                  <p className="text-sm font-medium text-[#141C24] leading-relaxed">
                    {rec.proposed_action}
                  </p>
                </div>

                <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 text-xs text-[#727983] pt-1">
                  <span>Why it came up: {rec.rationale}</span>
                  <div className="flex items-center space-x-4 shrink-0">
                    <button
                      type="button"
                      onClick={() => handleAskTwinAboutSuggestion(rec)}
                      className="inline-flex items-center font-semibold text-[#8A6228] hover:underline"
                    >
                      <MessageSquare className="w-3.5 h-3.5 mr-1" />
                      <span>Ask Twin</span>
                    </button>
                    <Link
                      to="/app/insights"
                      className="inline-flex items-center font-semibold text-[#0D5C54] hover:underline"
                    >
                      <span>Related insights</span>
                      <ArrowRight className="w-3.5 h-3.5 ml-1" />
                    </Link>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
};
