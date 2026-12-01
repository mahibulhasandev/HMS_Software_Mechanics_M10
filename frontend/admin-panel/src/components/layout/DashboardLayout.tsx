import React, { useState } from 'react';
import { Sidebar } from './Sidebar';
import { Header } from './Header';
import { NavigationItem, UserProfile } from '../../types';

interface DashboardLayoutProps {
  children: React.ReactNode;
  workspaceNav: NavigationItem[];
  managementNav: NavigationItem[];
  userProfile: UserProfile;
  pageTitle?: string;
}

export const DashboardLayout: React.FC<DashboardLayoutProps> = ({
  children,
  workspaceNav,
  managementNav,
  userProfile,
  pageTitle,
}) => {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  return (
    <div className="bg-[#f6f5fa] flex min-h-screen w-full relative overflow-x-hidden">
      {/* Desktop Sidebar (Fixed 244px as per Figma design) */}
      <div className="hidden md:block shrink-0">
        <Sidebar
          workspaceNav={workspaceNav}
          managementNav={managementNav}
          userProfile={userProfile}
        />
      </div>

      {/* Mobile Drawer Backdrop and Sidebar */}
      {mobileMenuOpen && (
        <div className="md:hidden fixed inset-0 z-50 flex">
          <div
            className="fixed inset-0 bg-black/40 transition-opacity"
            onClick={() => setMobileMenuOpen(false)}
          />
          <div className="relative z-10 w-[244px] bg-white h-full shadow-xl flex flex-col">
            <div className="flex justify-end p-2">
              <button
                type="button"
                onClick={() => setMobileMenuOpen(false)}
                className="text-[#77778b] text-[18px] p-2"
                aria-label="Close menu"
              >
                ✕
              </button>
            </div>
            <div className="flex-1 overflow-y-auto">
              <Sidebar
                workspaceNav={workspaceNav}
                managementNav={managementNav}
                userProfile={userProfile}
                onNavigate={() => setMobileMenuOpen(false)}
              />
            </div>
          </div>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex flex-col flex-1 min-w-0 min-h-screen">
        <Header
          userProfile={userProfile}
          onOpenMobileMenu={() => setMobileMenuOpen(true)}
          pageTitle={pageTitle}
        />
        <main className="flex-1 p-[16px] md:px-[28px] md:py-[25px] overflow-y-auto">
          {children}
        </main>
      </div>
    </div>
  );
};
