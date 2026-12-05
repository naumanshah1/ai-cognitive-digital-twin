import React, { useCallback, useEffect, useState } from 'react';
import { useLocation } from 'react-router-dom';
import {
  Send,
  Sparkles,
  MessageSquare,
  ShieldCheck,
  Info,
  AlertCircle,
  Clock,
  Sliders,
} from 'lucide-react';
import { api, ApiClientError } from '../../services/api';
import { useOptionalDemo } from '../../context/DemoContext';
import type {
  TwinAskResponse,
  TwinChatMessage,
  TwinConversationItem,
} from '../../types/api';

const STARTER_QUESTIONS = [
  'Why was my focus lower this week?',
  'What patterns have you noticed in my habits?',
  'How has my productivity changed this month?',
  'What should I improve tomorrow?',
  'Is my sleep pattern associated with my focus?',
  'What happens if I increase my sleep duration?',
  'Which habits seem to be helping me?',
];

export const AskTwinPage: React.FC = () => {
  const location = useLocation();
  const { sourceFilter } = useOptionalDemo();

  const [questionInput, setQuestionInput] = useState<string>('');
  const [turns, setTurns] = useState<TwinAskResponse[]>([]);
  const [pastHistory, setPastHistory] = useState<TwinConversationItem[]>([]);
  const [loadingHistory, setLoadingHistory] = useState<boolean>(true);
  const [asking, setAsking] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [pendingSimParams, setPendingSimParams] = useState<Record<string, number> | undefined>(undefined);

  const loadConversations = useCallback(async () => {
    setLoadingHistory(true);
    try {
      const res = await api.getTwinConversations(12);
      setPastHistory(res.items || []);
    } catch {
      setPastHistory([]);
    } finally {
      setLoadingHistory(false);
    }
  }, []);

  useEffect(() => {
    void loadConversations();
  }, [loadConversations]);

  useEffect(() => {
    const navState = location.state as {
      initialQuestion?: string;
      simulationParams?: Record<string, number>;
    } | null;
    if (navState?.initialQuestion) {
      setQuestionInput(navState.initialQuestion);
    }
    if (navState?.simulationParams) {
      setPendingSimParams(navState.simulationParams);
    }
  }, [location.state]);

  const submitQuestion = async (rawQuestion: string, simParams?: Record<string, number>) => {
    const q = rawQuestion.trim();
    if (q.length < 3 || asking) return;
    setAsking(true);
    setError(null);

    const historyMsgs: TwinChatMessage[] = turns.slice(-2).flatMap((t) => [
      { role: 'user' as const, content: t.question },
      { role: 'assistant' as const, content: t.answer },
    ]);

    try {
      const res = await api.askYourTwin({
        question: q,
        conversation_history: historyMsgs,
        simulation_params: simParams ?? pendingSimParams,
        source_filter: sourceFilter,
      });
      setTurns((prev) => [...prev, res]);
      setQuestionInput('');
      setPendingSimParams(undefined);
      void loadConversations();
    } catch (err: unknown) {
      setError(
        err instanceof ApiClientError
          ? err.message
          : 'Unable to reach your Cognitive Twin right now. Please try again shortly.'
      );
    } finally {
      setAsking(false);
    }
  };

  const handleFormSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    void submitQuestion(questionInput);
  };

  const handleLoadPastItem = (item: TwinConversationItem) => {
    setTurns([
      {
        request_id: item.request_id,
        question: item.question,
        answer: item.answer,
        highlights: item.highlights,
        practical_next_steps: [],
        simulation_preview: null,
        response_mode: item.response_mode,
        fallback_notice:
          item.response_mode === 'fallback'
            ? 'Generated using built-in summary rules when live AI wording was offline.'
            : null,
        data_provenance:
          item.data_provenance === 'synthetic_demo_telemetry'
            ? 'synthetic_demo'
            : item.data_provenance === 'mixed'
            ? 'mixed'
            : item.data_provenance === 'real_user_telemetry'
            ? 'user_reported'
            : 'unknown',
        provenance_label:
          item.data_provenance === 'synthetic_demo_telemetry'
            ? 'Sample data'
            : item.data_provenance === 'mixed'
            ? 'Your check-ins + Sample data'
            : item.data_provenance === 'real_user_telemetry'
            ? 'Your personal check-ins'
            : 'Logged history',
        provenance_note:
          'Reflects stored records strictly owned by your account. Predictive estimates use shared baseline models rather than per-user retraining.',
        non_clinical_note:
          'Cognitive Twin provides informational reflections only, not medical or clinical advice.',
        created_at: item.created_at,
      },
    ]);
  };

  return (
    <div className="space-y-6">
      <div>
        <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#8A6228] mb-1">
          Conversational Reflection
        </p>
        <h1 className="font-display text-3xl sm:text-4xl font-bold text-[#141C24]">
          Ask Your Twin
        </h1>
        <p className="mt-1.5 text-sm text-[#4E5661] max-w-2xl">
          Ask questions in everyday language about your sleep, focus, recent shifts, or hypothetical changes — grounded strictly in your own history.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left Rail: Starters & Past Reflections */}
        <aside className="lg:col-span-4 space-y-5">
          <section className="luxury-card rounded-2xl p-5 space-y-3">
            <div className="flex items-center space-x-2 text-xs font-bold uppercase tracking-wider text-[#141C24]">
              <Sparkles className="w-3.5 h-3.5 text-[#B4833E]" />
              <span>Suggested Questions</span>
            </div>
            <div className="space-y-1.5">
              {STARTER_QUESTIONS.map((q) => (
                <button
                  key={q}
                  type="button"
                  disabled={asking}
                  onClick={() => void submitQuestion(q)}
                  className="w-full text-left px-3 py-2 rounded-lg text-xs font-medium text-[#141C24] bg-[#FBF9F5] hover:bg-[#FAF3E3] border border-[#E6DFD3] transition-colors disabled:opacity-50"
                >
                  {q}
                </button>
              ))}
            </div>
          </section>

          <section className="luxury-card rounded-2xl p-5 space-y-3">
            <div className="flex items-center space-x-2 text-xs font-bold uppercase tracking-wider text-[#141C24]">
              <Clock className="w-3.5 h-3.5 text-[#0D5C54]" />
              <span>Recent Questions</span>
            </div>
            {loadingHistory ? (
              <p className="text-xs text-[#727983]">Loading history...</p>
            ) : pastHistory.length === 0 ? (
              <p className="text-xs text-[#727983]">Your previous questions will appear here.</p>
            ) : (
              <div className="space-y-1.5 max-h-60 overflow-y-auto pr-1">
                {pastHistory.map((item) => (
                  <button
                    key={item.request_id}
                    type="button"
                    onClick={() => handleLoadPastItem(item)}
                    className="w-full text-left px-3 py-2 rounded-lg text-xs bg-[#FBF9F5] hover:bg-[#F6F2EA] border border-[#E6DFD3]/80 transition-colors"
                  >
                    <p className="font-medium text-[#141C24] line-clamp-1">{item.question}</p>
                    <span className="text-[10px] text-[#727983]">
                      {new Date(item.created_at).toLocaleDateString()}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </section>
        </aside>

        {/* Right Canvas: Active Conversation & Input */}
        <section className="lg:col-span-8 luxury-card rounded-2xl p-5 sm:p-7 flex flex-col justify-between min-h-[540px] space-y-6">
          <div className="space-y-6 flex-1">
            {turns.length === 0 ? (
              <div className="py-12 text-center space-y-4">
                <div className="w-12 h-12 rounded-xl bg-[#132030] text-[#E3C284] flex items-center justify-center mx-auto">
                  <MessageSquare className="w-5 h-5" />
                </div>
                <div className="max-w-md mx-auto space-y-1.5">
                  <h2 className="font-display text-2xl font-bold text-[#141C24]">
                    Start a conversation with your Twin
                  </h2>
                  <p className="text-sm text-[#4E5661] leading-relaxed">
                    Pick a question on the left or ask your own below. Every answer stays grounded strictly in your personal logged history.
                  </p>
                </div>
              </div>
            ) : (
              <div className="space-y-6">
                {turns.map((turn) => (
                  <div key={turn.request_id} className="space-y-3">
                    {/* User Question Bubble */}
                    <div className="flex justify-end">
                      <div className="max-w-xl rounded-2xl rounded-br-xs bg-[#132030] text-white px-4 py-3 text-sm leading-relaxed shadow-2xs">
                        {turn.question}
                      </div>
                    </div>

                    {/* Twin Answer Card */}
                    <article className="luxury-surface rounded-2xl p-5 sm:p-6 space-y-4">
                      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E6DFD3] pb-3">
                        <div className="flex items-center space-x-2">
                          <span className="text-xs font-bold text-[#141C24]">Cognitive Twin</span>
                          <span
                            className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold border ${
                              turn.response_mode === 'ai'
                                ? 'bg-[#0D5C54]/10 text-[#0D5C54] border-[#0D5C54]/20'
                                : turn.response_mode === 'fallback'
                                ? 'bg-[#FAF3E3] text-[#5D4118] border-[#E3C284]'
                                : 'bg-white text-[#4E5661] border-[#E6DFD3]'
                            }`}
                          >
                            {turn.response_mode === 'ai'
                              ? 'AI Insights'
                              : turn.response_mode === 'fallback'
                              ? 'Built-in Summary'
                              : turn.response_mode === 'insufficient_data'
                              ? 'More History Needed'
                              : 'Clarification'}
                          </span>
                        </div>
                        <span className="inline-flex items-center space-x-1 px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-white text-[#4E5661] border border-[#E6DFD3]">
                          <ShieldCheck className="w-3 h-3 text-[#0D5C54]" />
                          <span>Source: {turn.provenance_label}</span>
                        </span>
                      </div>

                      {turn.fallback_notice && (
                        <div className="rounded-lg bg-white border border-[#E3C284] px-3 py-2 text-xs text-[#5D4118]">
                          {turn.fallback_notice}
                        </div>
                      )}

                      <p className="text-sm sm:text-base text-[#141C24] leading-relaxed">
                        {turn.answer}
                      </p>

                      {turn.highlights.length > 0 && (
                        <div className="space-y-1.5">
                          <p className="text-xs font-bold uppercase tracking-wider text-[#727983]">
                            Observed from your records
                          </p>
                          <ul className="space-y-1 text-xs text-[#141C24] list-disc pl-4">
                            {turn.highlights.map((h, idx) => (
                              <li key={idx} className="leading-relaxed">
                                {h}
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}

                      {turn.simulation_preview && (
                        <div className="rounded-xl bg-white border border-[#E6DFD3] p-4 space-y-2">
                          <div className="flex items-center space-x-1.5 text-xs font-bold text-[#0D5C54]">
                            <Sliders className="w-3.5 h-3.5" />
                            <span>Hypothetical Scenario Estimate</span>
                          </div>
                          <div className="flex items-center space-x-6 text-sm tabular-nums">
                            <span>
                              Baseline: <strong>{turn.simulation_preview.baseline_score ?? '—'}</strong>
                            </span>
                            <span>
                              Projected: <strong>{turn.simulation_preview.projected_score ?? '—'}</strong>
                            </span>
                            {turn.simulation_preview.delta_points !== null &&
                              turn.simulation_preview.delta_points !== undefined && (
                                <span className="font-semibold text-[#0D5C54]">
                                  {turn.simulation_preview.delta_points >= 0 ? '+' : ''}
                                  {turn.simulation_preview.delta_points} pts
                                </span>
                              )}
                          </div>
                          <p className="text-[11px] text-[#727983]">
                            {turn.simulation_preview.disclaimer}
                          </p>
                        </div>
                      )}

                      {turn.practical_next_steps.length > 0 && (
                        <div className="space-y-2">
                          <p className="text-xs font-bold uppercase tracking-wider text-[#727983]">
                            Practical next steps
                          </p>
                          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                            {turn.practical_next_steps.map((step, i) => (
                              <div key={i} className="rounded-xl bg-white border border-[#E6DFD3] p-3 text-xs space-y-1">
                                <p className="font-bold text-[#141C24]">{step.title}</p>
                                <p className="text-[#4E5661] leading-relaxed">{step.action}</p>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      <div className="pt-2 border-t border-[#E6DFD3]/80 flex items-start space-x-2 text-[11px] text-[#727983]">
                        <Info className="w-3.5 h-3.5 shrink-0 mt-0.5 text-[#0D5C54]" />
                        <span>
                          {turn.provenance_note} {turn.non_clinical_note}
                        </span>
                      </div>
                    </article>
                  </div>
                ))}
              </div>
            )}

            {asking && (
              <div className="luxury-surface rounded-2xl p-4 flex items-center space-x-3 text-xs text-[#4E5661]">
                <div className="w-4 h-4 border-2 border-[#0D5C54]/30 border-t-[#0D5C54] rounded-full animate-spin" />
                <span>Reviewing your logged history and preparing a clear answer...</span>
              </div>
            )}

            {error && (
              <div className="rounded-xl bg-rose-50 border border-rose-200 p-3.5 flex items-center space-x-2 text-xs text-rose-800">
                <AlertCircle className="w-4 h-4 shrink-0 text-rose-600" />
                <span>{error}</span>
              </div>
            )}
          </div>

          {/* Prompt Composer */}
          <form onSubmit={handleFormSubmit} className="pt-4 border-t border-[#E6DFD3] space-y-2">
            {pendingSimParams && (
              <div className="flex items-center justify-between px-3 py-1.5 rounded-lg bg-[#FAF3E3] border border-[#E3C284] text-[11px] text-[#5D4118]">
                <span>Includes scenario adjustments from What If?</span>
                <button
                  type="button"
                  onClick={() => setPendingSimParams(undefined)}
                  className="font-semibold hover:underline"
                >
                  Clear
                </button>
              </div>
            )}
            <div className="flex items-end gap-2.5">
              <textarea
                rows={3}
                value={questionInput}
                onChange={(e) => setQuestionInput(e.target.value)}
                placeholder="Ask a question about your focus, sleep, habits, or tomorrow's plan..."
                aria-label="Ask your Cognitive Twin"
                className="flex-1 resize-none px-4 py-3 rounded-xl bg-[#FBF9F5] border border-[#D8CBB5] text-sm text-[#141C24] placeholder-[#727983] focus:outline-none focus:ring-2 focus:ring-[#0D5C54]/20 focus:border-[#0D5C54]"
              />
              <button
                type="submit"
                disabled={asking || questionInput.trim().length < 3}
                className="inline-flex items-center justify-center px-5 py-3 rounded-xl text-sm font-semibold text-white bg-[#0D5C54] hover:bg-[#094740] transition-colors disabled:opacity-50 shrink-0"
              >
                <Send className="w-4 h-4 mr-1.5" />
                <span>Ask</span>
              </button>
            </div>
          </form>
        </section>
      </div>
    </div>
  );
};
