import React from 'react';
import { Link } from 'react-router-dom';
import { Leaf, ArrowLeft, ShieldCheck, Lock, EyeOff, Server } from 'lucide-react';

export const PrivacyPage: React.FC = () => {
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
            <ShieldCheck className="w-3.5 h-3.5" />
            <span>Privacy & Data Protection Policy</span>
          </div>
          <h1 className="text-3xl sm:text-4xl font-bold text-stone-900 tracking-tight">
            Privacy Policy
          </h1>
          <p className="mt-2 text-sm text-stone-500">
            Last updated: December 2026 · Cognitive Twin Personal Productivity & Habit Insights
          </p>
        </div>

        <div className="space-y-6 text-sm text-stone-700 leading-relaxed">
          <section className="bg-white border border-stone-200 rounded-2xl p-6 shadow-2xs">
            <h2 className="text-base font-semibold text-stone-900 flex items-center mb-2.5">
              <EyeOff className="w-4 h-4 text-teal-700 mr-2" />
              1. Your Daily Reflections & Sample Data Separation
            </h2>
            <p>
              In authenticated workspaces, Cognitive Twin analyzes{' '}
              <strong>persisted daily behavioural telemetry</strong> stored strictly under your account (
              <code>user_reported</code> check-ins). Where enabled for exploration, optional{' '}
              <strong>sample data</strong> (<code>synthetic_demo</code>) is clearly labeled and can be
              hidden or deleted from Settings at any time without affecting your own entries. A synthetic
              benchmark cohort is used only for offline model development, and predictive models are never
              retrained on individual users&apos; telemetry. The platform never records keystrokes,
              webcam feeds, screen captures, or private communications.
            </p>
          </section>

          <section className="bg-white border border-stone-200 rounded-2xl p-6 shadow-2xs">
            <h2 className="text-base font-semibold text-stone-900 flex items-center mb-2.5">
              <Lock className="w-4 h-4 text-teal-700 mr-2" />
              2. Authentication & Credential Storage
            </h2>
            <p>
              Account passwords are cryptographically salted and hashed using industry-standard{' '}
              <strong>PBKDF2-HMAC-SHA256</strong> with 600,000 iterations. Plaintext passwords are never
              logged, persisted, or transmitted back to clients. Authentication sessions use signed JSON
              Web Tokens (JWT) and are automatically invalidated upon sign out.
            </p>
          </section>

          <section className="bg-white border border-stone-200 rounded-2xl p-6 shadow-2xs">
            <h2 className="text-base font-semibold text-stone-900 flex items-center mb-2.5">
              <Server className="w-4 h-4 text-teal-700 mr-2" />
              3. Role-Based Access Isolation (RBAC)
            </h2>
            <p>
              The system implements strict server-enforced role-based access control. Regular
              authenticated users can view and edit only their own daily check-ins, personal patterns,
              and suggestions. Operational diagnostics, system health metrics, and technical inspection
              tools are restricted to authorized administrators.
            </p>
          </section>

          <div className="pt-6 border-t border-stone-200 flex justify-between items-center text-xs text-stone-500">
            <span>Cognitive Twin Privacy Framework</span>
            <Link to="/terms" className="text-teal-700 font-medium hover:underline">
              View Terms of Use →
            </Link>
          </div>
        </div>
      </main>
    </div>
  );
};
