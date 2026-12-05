import React from 'react';
import { NavLink, Link } from 'react-router-dom';
import {
  Sun,
  CheckSquare,
  TrendingUp,
  Compass,
  Sliders,
  MessageSquare,
  Lightbulb,
  CalendarDays,
  Settings,
  Shield,
  X,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';

interface UserSidebarProps {
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

export const USER_NAV_ITEMS = [
  { to: '/app', label: 'My Day', icon: Sun, end: true },
  { to: '/app/checkin', label: 'Daily Check-in', icon: CheckSquare },
  { to: '/app/progress', label: 'My Progress', icon: TrendingUp },
  { to: '/app/insights', label: 'Behavioural Insights', icon: Compass },
  { to: '/app/what-if', label: 'What If?', icon: Sliders },
  { to: '/app/ask', label: 'Ask Your Twin', icon: MessageSquare },
  { to: '/app/suggestions', label: 'Suggestions', icon: Lightbulb },
  { to: '/app/history', label: 'My History', icon: CalendarDays },
  { to: '/app/settings', label: 'Settings', icon: Settings },
];

export const UserSidebar: React.FC<UserSidebarProps> = ({ mobileOpen, onCloseMobile }) => {
  const { user, isAdmin } = useAuth();

  return (
    <>
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-[#132030]/35 backdrop-blur-xs lg:hidden"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-50 w-68 bg-white border-r border-[#E6DFD3] flex flex-col justify-between transition-transform duration-200 ease-in-out overflow-y-auto ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'
        }`}
      >
        <div>
          <div className="h-18 px-6 border-b border-[#E6DFD3]/80 flex items-center justify-between">
            <Link to="/app" onClick={onCloseMobile} className="flex items-center space-x-3 group">
              <div className="w-9 h-9 rounded-lg bg-[#132030] border border-[#B4833E]/40 flex items-center justify-center shadow-2xs group-hover:bg-[#0D5C54] transition-colors">
                <span className="font-display text-sm font-bold text-[#F3E5C8] tracking-tight">CT</span>
              </div>
              <div>
                <span className="font-display text-base font-bold text-[#141C24] block leading-tight">
                  Cognitive Twin
                </span>
                <span className="text-[10px] uppercase tracking-[0.14em] font-semibold text-[#8A6228] block">
                  Personal Intelligence
                </span>
              </div>
            </Link>

            <button
              type="button"
              onClick={onCloseMobile}
              className="p-1.5 rounded-lg text-stone-400 hover:text-[#141C24] hover:bg-[#F6F2EA] lg:hidden"
              aria-label="Close navigation menu"
            >
              <X className="w-5 h-5" />
            </button>
          </div>

          <div className="px-4 pt-5 pb-4">
            <p className="px-3 mb-2.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-[#727983]">
              Daily Workspace
            </p>
            <nav className="space-y-1" aria-label="Personal workspace navigation">
              {USER_NAV_ITEMS.slice(0, 6).map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  onClick={onCloseMobile}
                  className={({ isActive }) =>
                    `flex items-center space-x-3 px-3.5 py-2.5 rounded-lg text-sm font-medium transition-all ${
                      isActive
                        ? 'bg-[#132030] text-[#FBF9F5] shadow-xs'
                        : 'text-[#4E5661] hover:text-[#141C24] hover:bg-[#F6F2EA]'
                    }`
                  }
                >
                  {({ isActive }) => (
                    <>
                      <item.icon
                        className={`w-4 h-4 shrink-0 ${isActive ? 'text-[#E3C284]' : 'text-[#727983]'}`}
                        aria-hidden="true"
                      />
                      <span>{item.label}</span>
                    </>
                  )}
                </NavLink>
              ))}
            </nav>

            <p className="px-3 mt-6 mb-2.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-[#727983]">
              Journal &amp; Controls
            </p>
            <nav className="space-y-1" aria-label="Personal journal controls">
              {USER_NAV_ITEMS.slice(6).map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  onClick={onCloseMobile}
                  className={({ isActive }) =>
                    `flex items-center space-x-3 px-3.5 py-2.5 rounded-lg text-sm font-medium transition-all ${
                      isActive
                        ? 'bg-[#132030] text-[#FBF9F5] shadow-xs'
                        : 'text-[#4E5661] hover:text-[#141C24] hover:bg-[#F6F2EA]'
                    }`
                  }
                >
                  {({ isActive }) => (
                    <>
                      <item.icon
                        className={`w-4 h-4 shrink-0 ${isActive ? 'text-[#E3C284]' : 'text-[#727983]'}`}
                        aria-hidden="true"
                      />
                      <span>{item.label}</span>
                    </>
                  )}
                </NavLink>
              ))}
            </nav>
          </div>
        </div>

        <div className="p-4 border-t border-[#E6DFD3] space-y-3 bg-[#FBF9F5]">
          {isAdmin && (
            <Link
              to="/admin"
              onClick={onCloseMobile}
              className="flex items-center justify-center space-x-2 px-3 py-2 rounded-lg text-xs font-semibold text-[#8A6228] bg-[#FAF3E3] hover:bg-[#F4E7C9] border border-[#E3C284] transition-colors"
            >
              <Shield className="w-3.5 h-3.5" />
              <span>Admin Console</span>
            </Link>
          )}

          <div className="flex items-center space-x-3 px-1">
            <div className="w-8 h-8 rounded-full bg-[#0D5C54] text-white flex items-center justify-center text-xs font-semibold shrink-0">
              {(user?.display_name || user?.username || 'U').charAt(0).toUpperCase()}
            </div>
            <div className="min-w-0">
              <p className="text-xs font-semibold text-[#141C24] truncate">
                {user?.display_name || user?.username || 'Member'}
              </p>
              <p className="text-[11px] text-[#727983] truncate">
                {user?.email || 'Personal workspace'}
              </p>
            </div>
          </div>
        </div>
      </aside>
    </>
  );
};
