import React from 'react';
import { Link } from 'react-router-dom';
import { Menu, LogOut, CheckSquare, Sliders, MessageSquare } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';

interface UserHeaderProps {
  onOpenMobile: () => void;
}

export const UserHeader: React.FC<UserHeaderProps> = ({ onOpenMobile }) => {
  const { user, logout } = useAuth();

  const todayFormatted = new Intl.DateTimeFormat('en-US', {
    weekday: 'long',
    month: 'long',
    day: 'numeric',
  }).format(new Date());

  return (
    <header className="sticky top-0 z-30 h-18 bg-[#FBF9F5]/95 backdrop-blur-md border-b border-[#E6DFD3] px-4 sm:px-6 lg:px-10 flex items-center justify-between">
      <div className="flex items-center space-x-3">
        <button
          type="button"
          onClick={onOpenMobile}
          className="p-2 -ml-2 rounded-lg text-[#4E5661] hover:text-[#141C24] hover:bg-[#F6F2EA] lg:hidden focus:outline-none"
          aria-label="Open navigation menu"
        >
          <Menu className="w-5 h-5" aria-hidden="true" />
        </button>
        <div className="hidden sm:block">
          <p className="text-xs font-medium tracking-wide uppercase text-[#727983]">{todayFormatted}</p>
        </div>
      </div>

      <div className="flex items-center space-x-2.5">
        <Link
          to="/app/what-if"
          className="hidden md:inline-flex items-center space-x-1.5 px-3 py-1.5 rounded-lg text-xs font-medium text-[#141C24] bg-white border border-[#E6DFD3] hover:bg-[#F6F2EA] transition-colors"
        >
          <Sliders className="w-3.5 h-3.5 text-[#0D5C54]" aria-hidden="true" />
          <span>What If?</span>
        </Link>

        <Link
          to="/app/ask"
          className="hidden sm:inline-flex items-center space-x-1.5 px-3 py-1.5 rounded-lg text-xs font-medium text-[#141C24] bg-white border border-[#E6DFD3] hover:bg-[#F6F2EA] transition-colors"
        >
          <MessageSquare className="w-3.5 h-3.5 text-[#B4833E]" aria-hidden="true" />
          <span>Ask Twin</span>
        </Link>

        <Link
          to="/app/checkin"
          className="inline-flex items-center space-x-1.5 px-4 py-1.5 rounded-lg text-xs font-semibold bg-[#0D5C54] text-white hover:bg-[#094740] transition-colors shadow-2xs"
        >
          <CheckSquare className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Daily Check-in</span>
        </Link>

        <span className="hidden xl:inline-block text-xs font-medium text-[#4E5661] px-2">
          {user?.display_name || user?.username}
        </span>

        <button
          type="button"
          onClick={logout}
          className="inline-flex items-center space-x-1.5 text-xs font-medium text-[#4E5661] hover:text-[#141C24] px-3 py-1.5 rounded-lg border border-[#E6DFD3] bg-white hover:bg-[#F6F2EA] transition-colors"
        >
          <LogOut className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Sign out</span>
        </button>
      </div>
    </header>
  );
};
