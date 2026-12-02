import React from 'react';
import { LogOut } from 'lucide-react';
import { UserProfile } from '../../types';
import { useAuth } from '../../context/AuthContext';
import { Badge } from '../common/Badge';

interface HeaderProps {
  userProfile: UserProfile;
  onOpenMobileMenu?: () => void;
  pageTitle?: string;
}

export const Header: React.FC<HeaderProps> = ({
  userProfile,
  onOpenMobileMenu,
  pageTitle = 'Dashboard Overview',
}) => {
  const { isAuthenticated, sidebarUserProfile, activeEmployment, logout } = useAuth();
  const resolvedProfile = isAuthenticated ? sidebarUserProfile : userProfile;

  const formattedDate = new Intl.DateTimeFormat('en-US', {
    weekday: 'long',
    month: 'long',
    day: 'numeric',
    year: 'numeric',
  }).format(new Date());

  return (
    <>
      {/* Desktop Header */}
      <header className="hidden md:flex bg-white border-b border-[#eae8f1] h-[68px] items-center justify-between px-[28px] shrink-0 w-full z-10">
        <div className="flex flex-col gap-[3px]">
          <h1 className="font-bold text-[#202033] text-[17px] leading-tight">
            {pageTitle}
          </h1>
          <p className="font-normal text-[#77778b] text-[10px] leading-tight">
            {formattedDate} &nbsp;·&nbsp; {resolvedProfile.roleTitle}
            {activeEmployment?.hospital__name ? ` · ${activeEmployment.hospital__name}` : ''}
          </p>
        </div>

        <div className="flex items-center gap-[12px]">
          {activeEmployment && (
            <Badge variant="neutral">{activeEmployment.role.replace('_', ' ')}</Badge>
          )}

          {/* Header Avatar */}
          <div className="w-[32px] h-[32px] rounded-full bg-[#eee9ff] text-[#6d4aff] font-semibold text-[12px] flex items-center justify-center shrink-0 border border-[#eae8f1]">
            {resolvedProfile.name.charAt(0).toUpperCase()}
          </div>

          {isAuthenticated && (
            <button
              type="button"
              onClick={() => void logout()}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-[7px] border border-[#eae8f1] text-[#77778b] hover:text-red-600 hover:border-red-200 hover:bg-red-50 text-[11px] font-medium transition-colors"
            >
              <LogOut className="w-3.5 h-3.5" />
              <span>Sign Out</span>
            </button>
          )}
        </div>
      </header>

      {/* Mobile Top Bar */}
      <header className="md:hidden bg-[#f6f5fa] flex items-center justify-between px-[16px] pt-[18px] pb-[8px] w-full">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onOpenMobileMenu}
            className="text-[#202033] font-bold text-[19px] focus:outline-none p-1 -ml-1"
            aria-label="Open navigation menu"
          >
            ☰
          </button>
          <span className="font-bold text-[#202033] text-[17px] tracking-tight">
            HMS
          </span>
        </div>

        <div className="flex items-center gap-3 text-[#6d4aff] text-[15px]">
          {isAuthenticated && (
            <button
              type="button"
              onClick={() => void logout()}
              aria-label="Sign Out"
              className="text-[#77778b] hover:text-red-600 p-1"
            >
              <LogOut className="w-4 h-4" />
            </button>
          )}
          <div className="w-[22px] h-[22px] rounded-full bg-[#6d4aff] text-white text-[10px] flex items-center justify-center font-bold">
            {resolvedProfile.name.charAt(0).toUpperCase()}
          </div>
        </div>
      </header>
    </>
  );
};
