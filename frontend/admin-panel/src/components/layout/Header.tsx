import React from 'react';
import { UserProfile } from '../../types';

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
  return (
    <>
      {/* Desktop Header */}
      <header className="hidden md:flex bg-white border-b border-[#eae8f1] h-[68px] items-center justify-between px-[28px] shrink-0 w-full z-10">
        <div className="flex flex-col gap-[3px]">
          <h1 className="font-bold text-[#202033] text-[17px] leading-tight">
            {pageTitle}
          </h1>
          <p className="font-normal text-[#77778b] text-[10px] leading-tight">
            Monday, November 30, 2026 &nbsp;·&nbsp; {userProfile.roleTitle}
          </p>
        </div>

        <div className="flex items-center gap-[14px]">
          {/* Search Trigger */}
          <div className="flex items-center gap-1.5 px-3 py-1.5 rounded-[7px] bg-[#f8f7fb] border border-[#eae8f1] text-[#77778b] text-[11px] cursor-pointer hover:bg-[#f1eff7] transition-colors">
            <span>⌕</span>
            <span>Search</span>
          </div>

          {/* Notification Indicator */}
          <button
            type="button"
            className="text-[#77778b] text-[17px] hover:text-[#6d4aff] transition-colors focus:outline-none"
            title="Notifications"
          >
            ◉
          </button>

          {/* Header Avatar */}
          <div className="w-[32px] h-[32px] rounded-full bg-[#eee9ff] text-[#6d4aff] font-semibold text-[12px] flex items-center justify-center shrink-0 border border-[#eae8f1]">
            {userProfile.name.charAt(0)}
          </div>
        </div>
      </header>

      {/* Mobile Top Bar (Figma Node 4:350 & 4:382) */}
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
          <button type="button" aria-label="Notifications">◉</button>
          <div className="w-[18px] h-[18px] rounded-full bg-[#6d4aff] text-white text-[10px] flex items-center justify-center font-bold">
            {userProfile.name.charAt(0)}
          </div>
        </div>
      </header>
    </>
  );
};
