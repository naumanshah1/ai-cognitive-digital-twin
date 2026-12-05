import React from 'react';
import { NavLink, Link } from 'react-router-dom';
import {
  ShieldCheck,
  LayoutDashboard,
  Users,
  History,
  Activity,
  Lock,
  Settings,
  HeartPulse,
  ArrowLeft,
  X,
  TrendingUp,
  Lightbulb,
  Sliders,
  Bot,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';

interface AdminSidebarProps {
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

const ADMIN_OPS_ITEMS = [
  { to: '/admin', label: 'System Overview', icon: LayoutDashboard, end: true },
  { to: '/admin/users', label: 'User Management', icon: Users },
  { to: '/admin/health', label: 'System Health', icon: HeartPulse },
  { to: '/admin/security', label: 'Security & Governance', icon: Lock },
  { to: '/admin/configuration', label: 'Configuration', icon: Settings },
];

const ADMIN_TECHNICAL_ITEMS = [
  { to: '/admin/analytics', label: 'Model & ML Performance', icon: Activity },
  { to: '/admin/insights', label: 'Behavioural Insights', icon: TrendingUp },
  { to: '/admin/drift', label: 'Drift Detection', icon: Activity },
  { to: '/admin/recommendations', label: 'Recommendations Engine', icon: Lightbulb },
  { to: '/admin/simulation', label: 'What-if Simulation', icon: Sliders },
  { to: '/admin/agent', label: 'AI Agent Workspace', icon: Bot },
  { to: '/admin/audit', label: 'Execution History', icon: History },
];

export const AdminSidebar: React.FC<AdminSidebarProps> = ({ mobileOpen, onCloseMobile }) => {
  const { user } = useAuth();

  return (
    <>
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-slate-950/75 backdrop-blur-xs lg:hidden"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-50 w-72 bg-slate-950 border-r border-slate-800/80 flex flex-col justify-between transition-transform duration-200 ease-in-out overflow-y-auto ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'
        }`}
      >
        <div>
          <div className="h-16 px-5 border-b border-slate-800/80 flex items-center justify-between">
            <Link to="/admin" onClick={onCloseMobile} className="flex items-center space-x-3 group">
              <div className="w-9 h-9 rounded-lg bg-gradient-to-tr from-amber-600 to-rose-500 flex items-center justify-center shadow-md shadow-amber-500/20">
                <ShieldCheck className="w-5 h-5 text-white" aria-hidden="true" />
              </div>
              <div>
                <span className="text-sm font-bold text-white block">Cognitive Twin</span>
                <span className="text-[10px] uppercase tracking-wider font-semibold text-amber-400 block -mt-0.5">
                  Admin Console
                </span>
              </div>
            </Link>

            <button
              type="button"
              onClick={onCloseMobile}
              className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 lg:hidden"
              aria-label="Close mobile menu"
            >
              <X className="w-5 h-5" />
            </button>
          </div>

          <div className="p-4 space-y-5">
            <div>
              <p className="px-3 mb-2 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                Operations & Security
              </p>
              <nav className="space-y-1" aria-label="Admin Operations Navigation">
                {ADMIN_OPS_ITEMS.map((item) => (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.end}
                    onClick={onCloseMobile}
                    className={({ isActive }) =>
                      `flex items-center space-x-3 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                        isActive
                          ? 'bg-amber-500/15 text-amber-300 border border-amber-500/30'
                          : 'text-slate-400 hover:text-slate-200 hover:bg-slate-900'
                      }`
                    }
                  >
                    <item.icon className="w-4 h-4 shrink-0" aria-hidden="true" />
                    <span>{item.label}</span>
                  </NavLink>
                ))}
              </nav>
            </div>

            <div>
              <p className="px-3 mb-2 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                ML Pipeline & Agent Diagnostics
              </p>
              <nav className="space-y-1" aria-label="Admin Technical ML Navigation">
                {ADMIN_TECHNICAL_ITEMS.map((item) => (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    onClick={onCloseMobile}
                    className={({ isActive }) =>
                      `flex items-center space-x-3 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                        isActive
                          ? 'bg-amber-500/15 text-amber-300 border border-amber-500/30'
                          : 'text-slate-400 hover:text-slate-200 hover:bg-slate-900'
                      }`
                    }
                  >
                    <item.icon className="w-4 h-4 shrink-0" aria-hidden="true" />
                    <span>{item.label}</span>
                  </NavLink>
                ))}
              </nav>
            </div>
          </div>
        </div>

        <div className="p-4 border-t border-slate-800/80 space-y-3 bg-slate-950/60">
          <Link
            to="/app"
            onClick={onCloseMobile}
            className="flex items-center justify-center space-x-2 px-3 py-2 rounded-lg text-xs font-medium text-slate-300 bg-slate-900 hover:bg-slate-800 border border-slate-800 transition-colors"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            <span>Personal Workspace</span>
          </Link>

          <div className="flex items-center space-x-2.5 px-1">
            <div className="w-7 h-7 rounded-full bg-amber-600/30 border border-amber-500/40 flex items-center justify-center text-xs font-bold text-amber-300 shrink-0">
              {(user?.display_name || user?.username || 'A').charAt(0).toUpperCase()}
            </div>
            <div className="min-w-0">
              <p className="text-xs font-medium text-white truncate">
                {user?.display_name || user?.username || 'Administrator'}
              </p>
              <p className="text-[10px] text-amber-400 font-semibold uppercase tracking-wider">
                Admin Principal
              </p>
            </div>
          </div>
        </div>
      </aside>
    </>
  );
};
