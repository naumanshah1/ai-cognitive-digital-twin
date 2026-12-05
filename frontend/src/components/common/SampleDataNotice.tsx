import React from 'react';
import { Link } from 'react-router-dom';
import { Sparkles, Eye, Settings } from 'lucide-react';
import { useOptionalDemo } from '../../context/DemoContext';

interface SampleDataNoticeProps {
  userReportedCount: number;
  syntheticDemoCount: number;
  compact?: boolean;
}

export const SampleDataNotice: React.FC<SampleDataNoticeProps> = ({
  userReportedCount,
  syntheticDemoCount,
  compact = false,
}) => {
  const { sourceFilter, setSourceFilter } = useOptionalDemo();

  if (syntheticDemoCount <= 0) {
    return null;
  }

  const showingPersonalOnly = sourceFilter === 'user_reported';

  return (
    <div
      className={`rounded-xl border px-4 ${compact ? 'py-2' : 'py-2.5'} flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2.5 ${
        showingPersonalOnly
          ? 'bg-[#F6F2EA] border-[#E6DFD3] text-[#4E5661]'
          : 'bg-[#FBF9F5] border-[#E6DFD3] text-[#4E5661]'
      }`}
    >
      <div className="flex items-start sm:items-center space-x-2 text-xs leading-relaxed">
        {showingPersonalOnly ? (
          <Eye className="w-3.5 h-3.5 text-[#4E5661] shrink-0 mt-0.5 sm:mt-0" aria-hidden="true" />
        ) : (
          <Sparkles className="w-3.5 h-3.5 text-[#8A6228] shrink-0 mt-0.5 sm:mt-0" aria-hidden="true" />
        )}
        <div>
          <span className="font-semibold text-[#141C24]">
            {showingPersonalOnly ? 'Personal Check-ins Only' : 'Demonstration Profile Active'}
          </span>{' '}
          <span className="text-[#4E5661]">
            {showingPersonalOnly
              ? `Showing ${userReportedCount} personal check-in(s). ${syntheticDemoCount} demonstration day(s) remain isolated.`
              : userReportedCount > 0
              ? `(${userReportedCount} personal check-in(s) + ${syntheticDemoCount} demonstration days)`
              : `(${syntheticDemoCount} realistic demonstration days loaded for immediate exploration)`}
          </span>
        </div>
      </div>

      <div className="flex items-center space-x-2 shrink-0 text-xs">
        <button
          type="button"
          onClick={() => setSourceFilter(showingPersonalOnly ? 'all' : 'user_reported')}
          className="px-3 py-1 rounded-lg font-medium bg-white border border-[#E6DFD3] text-[#141C24] hover:bg-[#F6F2EA] transition-colors"
        >
          {showingPersonalOnly ? 'Include demonstration data' : 'Personal only'}
        </button>
        <Link
          to="/app/settings"
          className="inline-flex items-center space-x-1 px-2.5 py-1 rounded-lg font-medium text-[#4E5661] hover:text-[#141C24] transition-colors"
        >
          <Settings className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Settings</span>
        </Link>
      </div>
    </div>
  );
};
