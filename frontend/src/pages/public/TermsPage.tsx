import React from 'react';
import { Link } from 'react-router-dom';
import { Leaf, ArrowLeft, AlertTriangle, FileText, CheckCircle2 } from 'lucide-react';

export const TermsPage: React.FC = () => {
  return (
    <div className="min-h-screen bg-[#FAF8F5] text-stone-800">
      <nav className="border-b border-stone-200 bg-[#FAF8F5]/90 backdrop-blur-md sticky top-0 z-50">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
          <Link to="/" className="flex items-center space-x-2.5">
            <div className="w-8 h-8 rounded-xl bg-teal-700 flex items-center justify-center">
              <Leaf className="w-4 h-4 text-white" />
            </div>
            <span className="font-bold text-stone-900">Cognitive Twin</span>
          </Link>
          <Link to="/" className="text-xs font-medium text-stone-600 hover:text-stone-900 flex items-center">
            <ArrowLeft className="w-3.5 h-3.5 mr-1" />
            Back to Home
          </Link>
        </div>
      </nav>

      <main className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-14">
        <div className="border-b border-stone-200 pb-8 mb-8">
          <div className="inline-flex items-center space-x-2 px-3 py-1 rounded-full text-xs font-semibold bg-teal-50 text-teal-800 border border-teal-200 mb-4">
            <FileText className="w-3.5 h-3.5" />
            <span>Terms & Reflection Scope</span>
          </div>
          <h1 className="text-3xl sm:text-4xl font-bold text-stone-900 tracking-tight">
            Terms of Use
          </h1>
          <p className="mt-2 text-sm text-stone-500">
            Last updated: December 2026 · Cognitive Twin Personal Productivity & Habit Insights
          </p>
        </div>

        <div className="space-y-6 text-sm text-stone-700 leading-relaxed">
          <section className="bg-white border border-stone-200 rounded-2xl p-6 shadow-2xs">
            <h2 className="text-base font-semibold text-stone-900 flex items-center mb-2.5">
              <AlertTriangle className="w-4 h-4 text-amber-600 mr-2" />
              1. Non-Clinical & Observational Scope
            </h2>
            <p>
              Cognitive Twin is a personal productivity reflection tool.{' '}
              <strong>
                It does not provide medical, clinical, psychological, or psychiatric diagnosis or treatment.
              </strong>{' '}
              Pattern summaries and gentle suggestions describe observed correlations across your logged
              days and do not guarantee future performance or wellbeing outcomes.
            </p>
          </section>

          <section className="bg-white border border-stone-200 rounded-2xl p-6 shadow-2xs">
            <h2 className="text-base font-semibold text-stone-900 flex items-center mb-2.5">
              <CheckCircle2 className="w-4 h-4 text-teal-700 mr-2" />
              2. Acceptable Use
            </h2>
            <p>
              Users agree to use Cognitive Twin for personal reflection, education, and authorized
              evaluation purposes. Attempting to bypass role-based access controls or access other
              users&apos; records is prohibited.
            </p>
          </section>

          <div className="pt-6 border-t border-stone-200 flex justify-between items-center text-xs text-stone-500">
            <span>Cognitive Twin Terms of Use</span>
            <Link to="/privacy" className="text-teal-700 font-medium hover:underline">
              View Privacy Policy →
            </Link>
          </div>
        </div>
      </main>
    </div>
  );
};
