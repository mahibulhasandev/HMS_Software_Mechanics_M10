import React from 'react';
import { NavLink, Link } from 'react-router-dom';
import { NavigationItem, UserProfile } from '../../types';

interface SidebarProps {
  workspaceNav: NavigationItem[];
  managementNav: NavigationItem[];
  userProfile: UserProfile;
  onNavigate?: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({
  workspaceNav,
  managementNav,
  userProfile,
  onNavigate,
}) => {
  return (
    <aside className="bg-white border-r border-[#eae8f1] flex flex-col w-[244px] h-full min-h-screen px-[14px] pt-[24px] pb-[20px] shrink-0 select-none">
      {/* Brand */}
      <div className="flex items-center gap-[10px] pb-[20px] px-[2px]">
        <div className="w-[36px] h-[36px] rounded-full bg-[#6d4aff] flex items-center justify-center shrink-0 shadow-sm">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
            <path d="M12 5V19M5 12H19" stroke="white" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"/>
          </svg>
        </div>
        <div className="flex flex-col gap-[1px]">
          <span className="font-bold text-[#202033] text-[18px] leading-tight tracking-tight">
            HMS
          </span>
          <span className="font-semibold text-[#77778b] text-[8px] tracking-wider leading-none">
            HEALTH MANAGEMENT
          </span>
        </div>
      </div>

      {/* Navigation Groups */}
      <div className="flex flex-col flex-1 overflow-y-auto pr-1">
        {/* Workspace section */}
        <p className="font-semibold text-[#a2a0b0] text-[9px] tracking-wider uppercase px-[12px] py-[8px]">
          WORKSPACE
        </p>
        <div className="flex flex-col gap-[2px]">
          {workspaceNav.map((item) => (
            <NavLink
              key={item.id}
              to={item.path}
              end={item.path === '/platform' || item.path === '/hospital'}
              onClick={onNavigate}
              className={({ isActive }) =>
                `flex items-center gap-[12px] h-[40px] px-[12px] rounded-[8px] text-[13px] transition-colors whitespace-nowrap ${
                  isActive
                    ? 'bg-[#eee9ff] text-[#6d4aff] font-semibold'
                    : 'bg-white text-[#202033] hover:bg-[#f8f7fb] font-medium'
                }`
              }
            >
              <span className="text-[#6d4aff] text-[14px] shrink-0">◈</span>
              <span className="truncate">{item.label}</span>
            </NavLink>
          ))}
        </div>

        {/* Section spacer */}
        <div className="h-[12px] shrink-0" />

        {/* Management section */}
        <p className="font-semibold text-[#a2a0b0] text-[9px] tracking-wider uppercase px-[12px] py-[8px]">
          MANAGEMENT
        </p>
        <div className="flex flex-col gap-[2px]">
          {managementNav.map((item) => (
            <NavLink
              key={item.id}
              to={item.path}
              onClick={onNavigate}
              className={({ isActive }) =>
                `flex items-center gap-[12px] h-[40px] px-[12px] rounded-[8px] text-[13px] transition-colors whitespace-nowrap ${
                  isActive
                    ? 'bg-[#eee9ff] text-[#6d4aff] font-semibold'
                    : 'bg-white text-[#202033] hover:bg-[#f8f7fb] font-medium'
                }`
              }
            >
              <span className="text-[#6d4aff] text-[14px] shrink-0">◈</span>
              <span className="truncate">{item.label}</span>
            </NavLink>
          ))}
        </div>
      </div>

      {/* Role Switcher Pill (Helper for testing both Figma personas) */}
      <div className="my-2 p-2 bg-[#f8f7fb] rounded-[8px] border border-[#eae8f1]">
        <div className="flex items-center justify-between text-[9px] text-[#77778b] font-medium mb-1.5 px-0.5">
          <span>SWITCH VIEW:</span>
        </div>
        <div className="grid grid-cols-2 gap-1 text-[10px]">
          <Link
            to="/platform"
            className={`text-center py-1 rounded transition-colors ${
              userProfile.role === 'PLATFORM_SUPER_ADMIN'
                ? 'bg-[#6d4aff] text-white font-semibold'
                : 'text-[#77778b] hover:bg-[#eee9ff] hover:text-[#6d4aff]'
            }`}
          >
            Platform
          </Link>
          <Link
            to="/hospital"
            className={`text-center py-1 rounded transition-colors ${
              userProfile.role === 'HOSPITAL_ADMIN'
                ? 'bg-[#6d4aff] text-white font-semibold'
                : 'text-[#77778b] hover:bg-[#eee9ff] hover:text-[#6d4aff]'
            }`}
          >
            Hospital
          </Link>
        </div>
      </div>

      {/* Admin profile footer */}
      <div className="border-t border-[#eae8f1] flex items-center gap-[9px] pt-[14px] px-[2px] shrink-0">
        <div className="w-[32px] h-[32px] rounded-full bg-[#eee9ff] text-[#6d4aff] font-semibold text-[12px] flex items-center justify-center shrink-0">
          {userProfile.name.charAt(0)}
        </div>
        <div className="flex flex-col gap-[1px] min-w-0">
          <p className="font-semibold text-[#202033] text-[11px] truncate leading-tight">
            {userProfile.name}
          </p>
          <p className="font-normal text-[#77778b] text-[9px] truncate leading-tight">
            {userProfile.email}
          </p>
        </div>
      </div>
    </aside>
  );
};
