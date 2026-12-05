import React from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowRight,
  CheckCircle2,
  Compass,
  Sliders,
  MessageSquare,
  ShieldCheck,
  Clock,
} from 'lucide-react';

export const LandingPage: React.FC = () => {
  return (
    <div className="min-h-screen bg-[#FBF9F5] text-[#141C24] selection:bg-[#0D5C54] selection:text-white">
      {/* Editorial Top Bar */}
      <nav className="sticky top-0 z-50 bg-[#FBF9F5]/95 backdrop-blur-md border-b border-[#E6DFD3]">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 h-18 flex items-center justify-between">
          <Link to="/" className="flex items-center space-x-2.5 sm:space-x-3 group shrink-0">
            <div className="w-9 h-9 rounded-lg bg-[#132030] border border-[#B4833E]/40 flex items-center justify-center shadow-2xs group-hover:bg-[#0D5C54] transition-colors shrink-0">
              <span className="font-display text-sm font-bold text-[#F3E5C8] tracking-tight">CT</span>
            </div>
            <div>
              <span className="font-display text-sm sm:text-base font-bold text-[#141C24] tracking-tight block leading-tight whitespace-nowrap">
                Cognitive Twin
              </span>
              <span className="text-[9px] sm:text-[10px] uppercase tracking-[0.12em] sm:tracking-[0.14em] font-semibold text-[#8A6228] block whitespace-nowrap">
                Personal Intelligence
              </span>
            </div>
          </Link>

          <div className="hidden md:flex items-center space-x-8 text-sm font-medium text-[#4E5661]">
            <a href="#pillars" className="hover:text-[#141C24] transition-colors">
              Capabilities
            </a>
            <a href="#preview" className="hover:text-[#141C24] transition-colors">
              Executive View
            </a>
            <a href="#trust" className="hover:text-[#141C24] transition-colors">
              Privacy &amp; Approach
            </a>
          </div>

          <div className="flex items-center space-x-2 sm:space-x-3 shrink-0">
            <Link
              to="/signin"
              className="text-xs sm:text-sm font-medium text-[#4E5661] hover:text-[#141C24] px-2.5 sm:px-3 py-1.5 rounded-lg transition-colors whitespace-nowrap"
            >
              Sign in
            </Link>
            <Link
              to="/signup"
              className="inline-flex items-center justify-center text-xs sm:text-sm font-semibold text-white bg-[#132030] hover:bg-[#0D5C54] px-3 sm:px-4 py-2 rounded-lg transition-colors shadow-2xs whitespace-nowrap"
            >
              Get started
              <ArrowRight className="w-3.5 h-3.5 sm:w-4 sm:h-4 ml-1 sm:ml-1.5" aria-hidden="true" />
            </Link>
          </div>
        </div>
      </nav>

      {/* Hero Section */}
      <section className="pt-16 pb-20 sm:pt-24 sm:pb-28 border-b border-[#E6DFD3]">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-12 items-center">
            <div className="lg:col-span-6 space-y-6">
              <div className="inline-flex items-center space-x-2 px-3 py-1 rounded-full text-xs font-semibold bg-[#FAF3E3] text-[#5D4118] border border-[#E3C284]">
                <ShieldCheck className="w-3.5 h-3.5 text-[#8A6228]" aria-hidden="true" />
                <span>Private Personal Intelligence · Non-Clinical</span>
              </div>

              <h1 className="font-display text-4xl sm:text-5xl lg:text-6xl font-bold text-[#141C24] leading-[1.08]">
                Understand your habits. Improve your days.
              </h1>

              <p className="text-base sm:text-lg text-[#4E5661] leading-relaxed max-w-xl">
                Two minutes of evening reflection reveal how your sleep, deep focus, screen exposure,
                and energy connect — paired with interactive What-If scenarios and conversational AI.
              </p>

              <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3 pt-2">
                <Link
                  to="/signup"
                  className="inline-flex items-center justify-center px-6 py-3 rounded-lg text-sm font-semibold text-white bg-[#0D5C54] hover:bg-[#094740] shadow-xs transition-colors"
                >
                  Create your journal
                  <ArrowRight className="w-4 h-4 ml-2" aria-hidden="true" />
                </Link>
                <Link
                  to="/signin"
                  className="inline-flex items-center justify-center px-6 py-3 rounded-lg text-sm font-semibold text-[#141C24] bg-white hover:bg-[#F6F2EA] border border-[#D8CBB5] transition-colors"
                >
                  Sign in to workspace
                </Link>
              </div>

              <div className="pt-3 flex flex-wrap items-center gap-x-6 gap-y-2 text-xs text-[#4E5661]">
                <span className="flex items-center space-x-1.5">
                  <CheckCircle2 className="w-3.5 h-3.5 text-[#0D5C54]" aria-hidden="true" />
                  <span>2-minute daily check-in</span>
                </span>
                <span className="flex items-center space-x-1.5">
                  <CheckCircle2 className="w-3.5 h-3.5 text-[#0D5C54]" aria-hidden="true" />
                  <span>Behavioural insights &amp; What-If studio</span>
                </span>
                <span className="flex items-center space-x-1.5">
                  <CheckCircle2 className="w-3.5 h-3.5 text-[#0D5C54]" aria-hidden="true" />
                  <span>Conversational Ask Your Twin</span>
                </span>
              </div>
            </div>

            {/* Luxury Executive Preview Card */}
            <div id="preview" className="lg:col-span-6">
              <div className="rounded-2xl bg-[#132030] text-white border border-[#243449] shadow-lg p-6 sm:p-8 space-y-5">
                <div className="flex items-center justify-between border-b border-white/10 pb-4">
                  <div>
                    <p className="text-[11px] uppercase tracking-[0.14em] font-semibold text-[#E3C284]">
                      Weekly Rhythm Brief
                    </p>
                    <p className="font-display text-lg font-bold text-white mt-0.5">
                      Personal Habit Intelligence
                    </p>
                  </div>
                  <span className="px-3 py-1 rounded-full text-[11px] font-semibold bg-[#0D5C54]/30 text-emerald-200 border border-[#0D5C54]">
                    Grounded in check-ins
                  </span>
                </div>

                <div className="grid grid-cols-3 gap-3 tabular-nums">
                  <div className="p-3.5 rounded-xl bg-white/5 border border-white/10">
                    <p className="text-[11px] text-slate-300">Avg sleep</p>
                    <p className="font-display text-2xl font-bold text-white mt-1">7.6h</p>
                    <p className="text-[11px] text-emerald-300 mt-0.5">Restorative</p>
                  </div>
                  <div className="p-3.5 rounded-xl bg-white/5 border border-white/10">
                    <p className="text-[11px] text-slate-300">Deep focus</p>
                    <p className="font-display text-2xl font-bold text-white mt-1">4.9h</p>
                    <p className="text-[11px] text-[#E3C284] mt-0.5">+0.6h steady</p>
                  </div>
                  <div className="p-3.5 rounded-xl bg-white/5 border border-white/10">
                    <p className="text-[11px] text-slate-300">Tasks done</p>
                    <p className="font-display text-2xl font-bold text-white mt-1">86%</p>
                    <p className="text-[11px] text-slate-300 mt-0.5">Consistent pace</p>
                  </div>
                </div>

                <div className="p-4 rounded-xl bg-white/5 border border-[#E3C284]/30 space-y-1.5">
                  <div className="flex items-center space-x-2 text-xs font-semibold text-[#E3C284]">
                    <Compass className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>Behavioural Insight</span>
                  </div>
                  <p className="text-sm text-slate-100 leading-relaxed">
                    On days following 7+ hours of rest, deep focus averaged{' '}
                    <span className="font-semibold text-white">1.2 hours longer</span> alongside steadier evening energy.
                  </p>
                </div>

                <div className="p-4 rounded-xl bg-[#0D5C54]/25 border border-[#0D5C54]/60 flex items-start space-x-3">
                  <MessageSquare className="w-4 h-4 text-[#E3C284] mt-0.5 shrink-0" aria-hidden="true" />
                  <div>
                    <p className="text-xs font-semibold text-white">Ask Your Twin</p>
                    <p className="text-xs text-slate-200 mt-0.5 leading-relaxed">
                      &ldquo;What happens if I close screens 1 hour earlier before sleep?&rdquo; — Explore grounded answers and What-If scenarios directly.
                    </p>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Capabilities */}
      <section id="pillars" className="py-20 bg-white border-b border-[#E6DFD3]">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="max-w-2xl mb-12">
            <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#8A6228] mb-2">
              Three Connected Disciplines
            </p>
            <h2 className="font-display text-3xl sm:text-4xl font-bold text-[#141C24]">
              Clarity built for real daily schedules
            </h2>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-4 gap-5">
            <div className="luxury-surface p-6 rounded-2xl space-y-3">
              <div className="w-10 h-10 rounded-lg bg-[#132030] text-[#E3C284] flex items-center justify-center">
                <Clock className="w-5 h-5" aria-hidden="true" />
              </div>
              <h3 className="text-base font-bold text-[#141C24]">Daily Check-in</h3>
              <p className="text-xs text-[#4E5661] leading-relaxed">
                Fast tactile controls capture sleep, focus blocks, breaks, screens, and stress in under two minutes.
              </p>
            </div>

            <div className="luxury-surface p-6 rounded-2xl space-y-3">
              <div className="w-10 h-10 rounded-lg bg-[#0D5C54] text-white flex items-center justify-center">
                <Compass className="w-5 h-5" aria-hidden="true" />
              </div>
              <h3 className="text-base font-bold text-[#141C24]">Behavioural Insights</h3>
              <p className="text-xs text-[#4E5661] leading-relaxed">
                Dedicated personal breakdown of focus rhythm, sleep relationships, screen impact, strengths, and shifts.
              </p>
            </div>

            <div className="luxury-surface p-6 rounded-2xl space-y-3">
              <div className="w-10 h-10 rounded-lg bg-[#FAF3E3] text-[#8A6228] border border-[#E3C284] flex items-center justify-center">
                <Sliders className="w-5 h-5" aria-hidden="true" />
              </div>
              <h3 className="text-base font-bold text-[#141C24]">What If? Simulation</h3>
              <p className="text-xs text-[#4E5661] leading-relaxed">
                Adjust sleep, focus, breaks, and task scope against your real baseline to preview hypothetical outcomes.
              </p>
            </div>

            <div className="luxury-surface p-6 rounded-2xl space-y-3">
              <div className="w-10 h-10 rounded-lg bg-[#132030] text-white flex items-center justify-center">
                <MessageSquare className="w-5 h-5" aria-hidden="true" />
              </div>
              <h3 className="text-base font-bold text-[#141C24]">Ask Your Twin</h3>
              <p className="text-xs text-[#4E5661] leading-relaxed">
                Ask conversational questions grounded strictly in your own check-ins and honest data provenance.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* Trust Statement */}
      <section id="trust" className="py-16">
        <div className="max-w-3xl mx-auto px-4 sm:px-6 lg:px-8 text-center space-y-3">
          <h2 className="font-display text-2xl font-bold text-[#141C24]">
            Built for thoughtful self-reflection, never surveillance
          </h2>
          <p className="text-sm text-[#4E5661] leading-relaxed">
            Cognitive Twin never captures keystrokes or screens, and never offers medical diagnoses.
            Every insight separates personal check-ins, sample exploration data, statistical estimates,
            and hypothetical simulations with full clarity.
          </p>
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-[#E6DFD3] bg-white py-8">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-[#4E5661]">
          <div className="flex items-center space-x-2">
            <span className="font-display font-bold text-[#141C24]">Cognitive Twin</span>
            <span>· Personal Productivity &amp; Habit Intelligence</span>
          </div>
          <div className="flex items-center space-x-6">
            <Link to="/privacy" className="hover:text-[#141C24] transition-colors">
              Privacy Policy
            </Link>
            <Link to="/terms" className="hover:text-[#141C24] transition-colors">
              Terms of Use
            </Link>
            <Link to="/signin" className="hover:text-[#141C24] transition-colors">
              Sign In
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
};
