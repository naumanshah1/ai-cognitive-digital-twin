import React, { useState } from 'react';
import { Link, useNavigate, useLocation } from 'react-router-dom';
import { Leaf, Eye, EyeOff, Lock, Mail, ArrowRight, AlertCircle, CheckCircle2 } from 'lucide-react';
import { api, ApiClientError } from '../../services/api';
import { useAuth } from '../../context/AuthContext';

export const SignInPage: React.FC = () => {
  const navigate = useNavigate();
  const location = useLocation();
  const { login, authNotice, setAuthNotice } = useAuth();

  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setAuthNotice(null);

    if (!identifier.trim() || !password) {
      setError('Please provide both your email/username and password.');
      return;
    }

    setLoading(true);
    try {
      const response = await api.login({
        email_or_username: identifier.trim(),
        password,
      });

      await login(response.token, response.user);

      const role =
        response.user.role ||
        (response.user.roles && response.user.roles.includes('admin') ? 'admin' : 'user');
      const fromPath = (location.state as { from?: { pathname: string } })?.from?.pathname;

      if (fromPath && !fromPath.startsWith('/signin') && !fromPath.startsWith('/signup')) {
        navigate(fromPath, { replace: true });
      } else {
        navigate(role === 'admin' ? '/admin' : '/app', { replace: true });
      }
    } catch (err: unknown) {
      if (err instanceof ApiClientError) {
        setError(err.message || 'Authentication failed. Please verify your credentials.');
      } else {
        setError('Unable to connect to authentication server. Please verify backend is running.');
      }
    } finally {
      setLoading(false);
    }
  };

  const handleQuickFill = (email: string, pass: string) => {
    setIdentifier(email);
    setPassword(pass);
    setError(null);
  };

  return (
    <div className="min-h-screen bg-[#FAF8F5] flex flex-col justify-center py-12 px-4 sm:px-6 lg:px-8 text-stone-900">
      <div className="sm:mx-auto sm:w-full sm:max-w-md text-center">
        <Link to="/" className="inline-flex items-center space-x-2.5 group mb-6">
          <div className="w-10 h-10 rounded-xl bg-teal-700 flex items-center justify-center shadow-xs group-hover:bg-teal-800 transition-colors">
            <Leaf className="w-5 h-5 text-white" aria-hidden="true" />
          </div>
          <div className="text-left">
            <span className="text-lg font-bold text-stone-900 block tracking-tight">Cognitive Twin</span>
            <span className="text-[11px] font-medium text-teal-700 block -mt-0.5">
              Personal Habit Journal
            </span>
          </div>
        </Link>
        <h2 className="text-2xl sm:text-3xl font-bold text-stone-900 tracking-tight">
          Welcome back
        </h2>
        <p className="mt-2 text-sm text-stone-600">
          New here?{' '}
          <Link to="/signup" className="font-semibold text-teal-700 hover:text-teal-800 transition-colors">
            Create a personal account
          </Link>
        </p>
      </div>

      <div className="mt-8 sm:mx-auto sm:w-full sm:max-w-md">
        <div className="bg-white py-8 px-6 sm:px-9 shadow-sm rounded-3xl border border-stone-200">
          {authNotice && (
            <div className="mb-5 p-3.5 rounded-xl bg-teal-50 border border-teal-200 flex items-start space-x-2.5 text-xs text-teal-900">
              <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5 text-teal-700" />
              <span>{authNotice}</span>
            </div>
          )}

          {error && (
            <div className="mb-5 p-3.5 rounded-xl bg-rose-50 border border-rose-200 flex items-start space-x-2.5 text-xs text-rose-800">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-rose-600" />
              <span>{error}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-5">
            <div>
              <label htmlFor="identifier" className="block text-xs font-semibold text-stone-700 mb-1.5">
                Email or username
              </label>
              <div className="relative">
                <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-stone-400">
                  <Mail className="w-4 h-4" />
                </div>
                <input
                  id="identifier"
                  type="text"
                  autoComplete="username"
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  placeholder="you@example.com"
                  className="block w-full pl-10 pr-3.5 py-2.5 bg-[#FAF8F5] border border-stone-300 rounded-xl text-stone-900 placeholder-stone-400 text-sm focus:outline-none focus:ring-2 focus:ring-teal-600/20 focus:border-teal-700 transition"
                />
              </div>
            </div>

            <div>
              <label htmlFor="password" className="block text-xs font-semibold text-stone-700 mb-1.5">
                Password
              </label>
              <div className="relative">
                <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-stone-400">
                  <Lock className="w-4 h-4" />
                </div>
                <input
                  id="password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="block w-full pl-10 pr-10 py-2.5 bg-[#FAF8F5] border border-stone-300 rounded-xl text-stone-900 placeholder-stone-400 text-sm focus:outline-none focus:ring-2 focus:ring-teal-600/20 focus:border-teal-700 transition"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  className="absolute inset-y-0 right-0 pr-3.5 flex items-center text-stone-400 hover:text-stone-700"
                  aria-label="Toggle password visibility"
                >
                  {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full flex items-center justify-center py-3 px-4 rounded-full text-sm font-semibold text-white bg-teal-700 hover:bg-teal-800 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-teal-700 shadow-xs transition disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {loading ? (
                <span className="flex items-center">
                  <span className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin mr-2" />
                  Signing in...
                </span>
              ) : (
                <span className="flex items-center">
                  Sign in
                  <ArrowRight className="w-4 h-4 ml-2" />
                </span>
              )}
            </button>
          </form>

          {(import.meta.env.DEV || import.meta.env.MODE === 'test') && (
            <div className="mt-6 pt-5 border-t border-stone-200">
              <span className="block text-[11px] font-semibold text-stone-400 uppercase tracking-wider mb-2 text-center">
                Quick Test Accounts
              </span>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => handleQuickFill('demo@cognitivetwin.ai', 'DemoPass123!')}
                  className="px-3 py-2 text-xs font-medium rounded-xl bg-stone-50 hover:bg-stone-100 text-stone-700 border border-stone-200 transition text-center"
                >
                  Regular User
                  <span className="block text-[10px] text-stone-500">demo@cognitivetwin.ai</span>
                </button>
                <button
                  type="button"
                  onClick={() => handleQuickFill('admin@cognitivetwin.ai', 'AdminPass123!')}
                  className="px-3 py-2 text-xs font-medium rounded-xl bg-stone-50 hover:bg-stone-100 text-stone-700 border border-stone-200 transition text-center"
                >
                  Administrator
                  <span className="block text-[10px] text-stone-500">admin@cognitivetwin.ai</span>
                </button>
              </div>
            </div>
          )}
        </div>

        <div className="mt-6 text-center text-xs text-stone-500 space-x-4">
          <Link to="/" className="hover:text-stone-900 transition-colors">
            ← Back to home
          </Link>
          <Link to="/privacy" className="hover:text-stone-900 transition-colors">
            Privacy
          </Link>
          <Link to="/terms" className="hover:text-stone-900 transition-colors">
            Terms
          </Link>
        </div>
      </div>
    </div>
  );
};
