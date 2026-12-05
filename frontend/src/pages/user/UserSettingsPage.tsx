import React, { useEffect, useState } from 'react';
import {
  User,
  Key,
  Shield,
  CheckCircle2,
  AlertCircle,
  Eye,
  EyeOff,
  Database,
  Trash2,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { useOptionalDemo } from '../../context/DemoContext';
import { api, ApiClientError } from '../../services/api';

export const UserSettingsPage: React.FC = () => {
  const { user, token, clearSession, setAuthNotice } = useAuth();
  const { sourceFilter, setSourceFilter } = useOptionalDemo();

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showCurrent, setShowCurrent] = useState(false);
  const [showNew, setShowNew] = useState(false);

  const [loading, setLoading] = useState(false);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const [userReportedCount, setUserReportedCount] = useState<number>(0);
  const [syntheticDemoCount, setSyntheticDemoCount] = useState<number>(0);
  const [confirmDeleteSample, setConfirmDeleteSample] = useState<boolean>(false);
  const [deletingSample, setDeletingSample] = useState<boolean>(false);
  const [sampleFeedback, setSampleFeedback] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    if (!token) return;
    api
      .getTodayCheckinStatus(undefined, token)
      .then((res) => {
        if (!active) return;
        setUserReportedCount(res.user_reported_count);
        setSyntheticDemoCount(res.synthetic_demo_count);
      })
      .catch(() => {
        // Silent in unit tests
      });
    return () => {
      active = false;
    };
  }, [token]);

  const handlePasswordChange = async (e: React.FormEvent) => {
    e.preventDefault();
    setSuccessMessage(null);
    setErrorMessage(null);

    if (newPassword.length < 8) {
      setErrorMessage('New password must be at least 8 characters long.');
      return;
    }

    if (newPassword !== confirmPassword) {
      setErrorMessage('New password and confirmation do not match.');
      return;
    }

    if (currentPassword === newPassword) {
      setErrorMessage('New password must be different from your current password.');
      return;
    }

    setLoading(true);
    try {
      await api.changePassword(
        {
          current_password: currentPassword,
          new_password: newPassword,
        },
        token || undefined
      );

      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      const msg = 'Password changed. Please sign in again with your new password.';
      setSuccessMessage(msg);
      setAuthNotice(msg);
      clearSession();
    } catch (err: unknown) {
      if (err instanceof ApiClientError) {
        setErrorMessage(err.message || 'Failed to update password.');
      } else {
        setErrorMessage('Network error updating password. Please try again.');
      }
    } finally {
      setLoading(false);
    }
  };

  const handleDeleteSampleData = async () => {
    setDeletingSample(true);
    setSampleFeedback(null);
    try {
      const res = await api.deleteSampleData();
      setSyntheticDemoCount(0);
      setUserReportedCount(res.remaining_user_reported_count);
      setConfirmDeleteSample(false);
      setSourceFilter('all');
      setSampleFeedback(res.message);
    } catch (err: unknown) {
      setSampleFeedback(
        err instanceof ApiClientError ? err.message : 'Unable to remove sample data right now.'
      );
    } finally {
      setDeletingSample(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[#8A6228] mb-1">
          Account &amp; Governance
        </p>
        <h1 className="font-display text-3xl sm:text-4xl font-bold text-[#141C24] tracking-tight">
          Settings
        </h1>
        <p className="mt-1.5 text-sm text-[#4E5661]">
          Manage your profile, sample data preferences, privacy boundaries, and account security.
        </p>
      </div>

      {/* Data & Sample Dataset Governance */}
      <section className="bg-white border border-stone-200 rounded-3xl p-6 shadow-2xs space-y-5">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div className="flex items-center space-x-3">
            <div className="p-2.5 bg-teal-50 text-teal-700 rounded-xl">
              <Database className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-stone-900">Your Journal & Sample Data</h2>
              <p className="text-xs text-stone-500">
                Choose how sample exploration records appear alongside your personal daily check-ins.
              </p>
            </div>
          </div>
          <div className="flex items-center space-x-2 text-xs">
            <span className="px-3 py-1 rounded-full bg-teal-50 text-teal-800 border border-teal-200 font-semibold">
              {userReportedCount} personal
            </span>
            {syntheticDemoCount > 0 && (
              <span className="px-3 py-1 rounded-full bg-amber-50 text-amber-800 border border-amber-200 font-semibold">
                {syntheticDemoCount} sample
              </span>
            )}
          </div>
        </div>

        {syntheticDemoCount === 0 && (
          <p className="text-xs text-stone-600 pt-1 border-t border-stone-100 leading-relaxed">
            Your workspace is driven strictly by your genuine personal check-ins. No preloaded sample exploration data is attached to your account.
          </p>
        )}

        {sampleFeedback && (
          <div className="flex items-center space-x-2 p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-800">
            <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600" />
            <span>{sampleFeedback}</span>
          </div>
        )}

        {syntheticDemoCount > 0 && (
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 pt-1 border-t border-stone-100">
            <div className="space-y-1">
              <p className="text-sm font-semibold text-stone-900">Active data view</p>
              <p className="text-xs text-stone-500">
                Switch to personal entries only at any time without deleting sample history.
              </p>
            </div>
            <div className="inline-flex bg-[#FAF8F5] border border-stone-200 rounded-full p-1">
              <button
                type="button"
                onClick={() => setSourceFilter('all')}
                className={`px-3.5 py-1.5 rounded-full text-xs font-semibold transition-colors ${
                  sourceFilter === 'all' ? 'bg-teal-700 text-white' : 'text-stone-600 hover:text-stone-900'
                }`}
              >
                Include sample data
              </button>
              <button
                type="button"
                onClick={() => setSourceFilter('user_reported')}
                className={`px-3.5 py-1.5 rounded-full text-xs font-semibold transition-colors ${
                  sourceFilter === 'user_reported'
                    ? 'bg-teal-700 text-white'
                    : 'text-stone-600 hover:text-stone-900'
                }`}
              >
                Personal check-ins only
              </button>
            </div>
          </div>
        )}

        {syntheticDemoCount > 0 && (
          <div className="pt-3 border-t border-stone-100 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
            <div>
              <p className="text-sm font-semibold text-stone-900">Remove sample dataset</p>
              <p className="text-xs text-stone-500">
                Permanently deletes the {syntheticDemoCount} synthetic demo day(s). Your personal check-ins stay untouched.
              </p>
            </div>
            {!confirmDeleteSample ? (
              <button
                type="button"
                onClick={() => setConfirmDeleteSample(true)}
                className="inline-flex items-center space-x-1.5 px-4 py-2 rounded-full text-xs font-semibold text-rose-700 bg-rose-50 hover:bg-rose-100 border border-rose-200 transition-colors shrink-0"
              >
                <Trash2 className="w-3.5 h-3.5" />
                <span>Delete sample data</span>
              </button>
            ) : (
              <div className="flex items-center space-x-2 shrink-0">
                <button
                  type="button"
                  onClick={() => setConfirmDeleteSample(false)}
                  className="px-3.5 py-2 rounded-full text-xs font-semibold text-stone-600 bg-stone-100 hover:bg-stone-200"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={deletingSample}
                  onClick={handleDeleteSampleData}
                  className="px-4 py-2 rounded-full text-xs font-semibold text-white bg-rose-600 hover:bg-rose-700 disabled:opacity-50"
                >
                  {deletingSample ? 'Removing...' : 'Confirm delete'}
                </button>
              </div>
            )}
          </div>
        )}
      </section>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Account Profile Card */}
        <div className="bg-white border border-stone-200 rounded-3xl p-6 shadow-2xs">
          <div className="flex items-center space-x-3 mb-6">
            <div className="p-2.5 bg-teal-50 text-teal-700 rounded-xl">
              <User className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-stone-900">Account Profile</h2>
              <p className="text-xs text-stone-500">Your registered identity details</p>
            </div>
          </div>

          <div className="space-y-4">
            <div>
              <label className="text-xs font-medium text-stone-500 block mb-1">Display Name</label>
              <div className="text-sm font-medium text-stone-900 bg-[#FAF8F5] border border-stone-200 rounded-xl px-3.5 py-2.5">
                {user?.display_name || user?.username || 'Personal User'}
              </div>
            </div>

            <div>
              <label className="text-xs font-medium text-stone-500 block mb-1">Email Address</label>
              <div className="text-sm font-medium text-stone-900 bg-[#FAF8F5] border border-stone-200 rounded-xl px-3.5 py-2.5">
                {user?.email || 'N/A'}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-4">
              <div>
                <label className="text-xs font-medium text-stone-500 block mb-1">Workspace</label>
                <div className="inline-flex items-center space-x-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-teal-50 text-teal-800 border border-teal-200">
                  <Shield className="w-3.5 h-3.5" />
                  <span className="capitalize">{user?.role || 'user'}</span>
                </div>
              </div>
              <div>
                <label className="text-xs font-medium text-stone-500 block mb-1">Status</label>
                <div className="inline-flex items-center space-x-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-emerald-50 text-emerald-800 border border-emerald-200">
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  <span>Active</span>
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Change Password Card */}
        <div className="bg-white border border-stone-200 rounded-3xl p-6 shadow-2xs">
          <div className="flex items-center space-x-3 mb-6">
            <div className="p-2.5 bg-amber-50 text-amber-700 rounded-xl">
              <Key className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-stone-900">Security & Password</h2>
              <p className="text-xs text-stone-500">Update your sign-in password</p>
            </div>
          </div>

          <form onSubmit={handlePasswordChange} className="space-y-4">
            {successMessage && (
              <div className="flex items-center space-x-2 p-3 bg-emerald-50 border border-emerald-200 rounded-xl text-emerald-800 text-xs">
                <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600" />
                <span>{successMessage}</span>
              </div>
            )}

            {errorMessage && (
              <div className="flex items-center space-x-2 p-3 bg-rose-50 border border-rose-200 rounded-xl text-rose-800 text-xs">
                <AlertCircle className="w-4 h-4 shrink-0 text-rose-600" />
                <span>{errorMessage}</span>
              </div>
            )}

            <div>
              <label htmlFor="curr-pass" className="text-xs font-medium text-stone-600 block mb-1">
                Current password
              </label>
              <div className="relative">
                <input
                  id="curr-pass"
                  type={showCurrent ? 'text' : 'password'}
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  required
                  placeholder="Enter current password"
                  className="w-full bg-[#FAF8F5] border border-stone-300 rounded-xl px-3.5 py-2.5 text-sm text-stone-900 focus:outline-none focus:border-teal-700 pr-10"
                />
                <button
                  type="button"
                  onClick={() => setShowCurrent(!showCurrent)}
                  className="absolute right-3 top-2.5 text-stone-400 hover:text-stone-700"
                  aria-label="Toggle current password"
                >
                  {showCurrent ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            <div>
              <label htmlFor="new-pass" className="text-xs font-medium text-stone-600 block mb-1">
                New password (min 8 chars)
              </label>
              <div className="relative">
                <input
                  id="new-pass"
                  type={showNew ? 'text' : 'password'}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  required
                  placeholder="Enter new password"
                  className="w-full bg-[#FAF8F5] border border-stone-300 rounded-xl px-3.5 py-2.5 text-sm text-stone-900 focus:outline-none focus:border-teal-700 pr-10"
                />
                <button
                  type="button"
                  onClick={() => setShowNew(!showNew)}
                  className="absolute right-3 top-2.5 text-stone-400 hover:text-stone-700"
                  aria-label="Toggle new password"
                >
                  {showNew ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            <div>
              <label htmlFor="conf-pass" className="text-xs font-medium text-stone-600 block mb-1">
                Confirm new password
              </label>
              <input
                id="conf-pass"
                type="password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                required
                placeholder="Confirm new password"
                className="w-full bg-[#FAF8F5] border border-stone-300 rounded-xl px-3.5 py-2.5 text-sm text-stone-900 focus:outline-none focus:border-teal-700"
              />
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full py-2.5 px-5 rounded-full text-sm font-semibold text-white bg-teal-700 hover:bg-teal-800 transition-colors disabled:opacity-50"
            >
              {loading ? 'Updating password...' : 'Update password'}
            </button>
          </form>
        </div>
      </div>

      {/* Activity Sources & Consent */}
      <section className="bg-white border border-stone-200 rounded-3xl p-6 shadow-2xs space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
          <div>
            <h2 className="text-base font-bold text-stone-900">Activity Sources &amp; Consent</h2>
            <p className="text-xs text-stone-500">
              Only genuine user-reported check-ins or explicitly connected tools appear in your personal workspace.
            </p>
          </div>
          <span className="inline-flex items-center px-3 py-1 rounded-full bg-teal-50 text-teal-800 border border-teal-200 text-xs font-semibold self-start">
            Consent-first collection
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
          <div className="rounded-2xl bg-[#FAF8F5] border border-teal-200/80 p-4 flex items-start justify-between gap-3">
            <div>
              <p className="text-sm font-semibold text-stone-900">Daily Evening Check-in</p>
              <p className="text-xs text-stone-500 mt-0.5">
                Manual check-ins saved directly by you with full per-day edit support.
              </p>
            </div>
            <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200 shrink-0">
              Active
            </span>
          </div>

          <div className="rounded-2xl bg-[#FAF8F5] border border-stone-200 p-4 flex items-start justify-between gap-3">
            <div>
              <p className="text-sm font-semibold text-stone-900">Calendar Sync</p>
              <p className="text-xs text-stone-500 mt-0.5">
                Read meeting load and focus blocks only after explicit OAuth consent.
              </p>
            </div>
            <span className="px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-stone-100 text-stone-600 border border-stone-200 shrink-0">
              Consent Required · Planned
            </span>
          </div>

          <div className="rounded-2xl bg-[#FAF8F5] border border-stone-200 p-4 flex items-start justify-between gap-3">
            <div>
              <p className="text-sm font-semibold text-stone-900">Task Management Integrations</p>
              <p className="text-xs text-stone-500 mt-0.5">
                Import completed vs. planned task counts from external task apps with opt-in permission.
              </p>
            </div>
            <span className="px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-stone-100 text-stone-600 border border-stone-200 shrink-0">
              Consent Required · Planned
            </span>
          </div>

          <div className="rounded-2xl bg-[#FAF8F5] border border-stone-200 p-4 flex items-start justify-between gap-3">
            <div>
              <p className="text-sm font-semibold text-stone-900">Screen-Time &amp; Wearables</p>
              <p className="text-xs text-stone-500 mt-0.5">
                Optional sleep and screen exposure sync — disabled until you connect a device.
              </p>
            </div>
            <span className="px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-stone-100 text-stone-600 border border-stone-200 shrink-0">
              Consent Required · Planned
            </span>
          </div>
        </div>
      </section>

      {/* Data Boundary Transparency */}
      <div className="bg-stone-100/80 border border-stone-200 rounded-2xl p-5 flex items-start space-x-3 text-xs text-stone-600">
        <Shield className="w-4 h-4 text-teal-700 mt-0.5 shrink-0" />
        <div className="space-y-1">
          <p className="font-semibold text-stone-900">
            Real Telemetry &amp; Synthetic Model Training Boundary
          </p>
          <p className="leading-relaxed">
            Your personal reflections are analyzed exclusively from your own persisted entries. Predictive
            models are trained offline on a synthetic benchmark cohort and are never trained or retrained
            on your personal telemetry.
          </p>
        </div>
      </div>
    </div>
  );
};
