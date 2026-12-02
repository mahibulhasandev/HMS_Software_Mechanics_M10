import React from 'react';
import { DashboardLayout } from '../layout/DashboardLayout';
import { UserProfile, NavigationItem } from '../../types';

interface PlaceholderPageProps {
  title: string;
  category: string;
  userProfile: UserProfile;
  workspaceNav: NavigationItem[];
  managementNav: NavigationItem[];
}

export const PlaceholderPage: React.FC<PlaceholderPageProps> = ({
  title,
  category,
  userProfile,
  workspaceNav,
  managementNav,
}) => {
  return (
    <DashboardLayout
      workspaceNav={workspaceNav}
      managementNav={managementNav}
      userProfile={userProfile}
    >
      <div className="bg-white border border-[#eae8f1] rounded-[12px] p-[28px] max-w-[1440px] mx-auto min-h-[400px] flex flex-col items-center justify-center text-center">
        <div className="w-[48px] h-[48px] rounded-full bg-[#eee9ff] text-[#6d4aff] flex items-center justify-center text-[22px] mb-4">
          ◈
        </div>
        <h2 className="text-[#202033] text-[20px] font-bold mb-1">
          {title}
        </h2>
        <p className="text-[#77778b] text-[12px] max-w-[420px] mb-6">
          This section ({category}) is part of the HMS {userProfile.roleTitle} workspace. Backend integration will be connected in the next phase.
        </p>
        <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-[6px] bg-[#f8f7fb] border border-[#eae8f1] text-[11px] text-[#77778b]">
          <span className="w-2 h-2 rounded-full bg-[#159b72]"></span>
          <span>Module ready for API wireup</span>
        </div>
      </div>
    </DashboardLayout>
  );
};
