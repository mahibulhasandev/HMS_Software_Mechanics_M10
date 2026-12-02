import React, { useEffect, useState } from 'react';
import { NavLink, Link } from 'react-router-dom';
import { Building2, LogOut } from 'lucide-react';
import { Hospital, NavigationItem, UserProfile } from '../../types';
import { useAuth } from '../../context/AuthContext';
import { hospitalService, isAbortError } from '../../services/hospitalService';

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
  const {
    isAuthenticated,
    isPlatformSuperAdmin,
    employments,
    activeHospitalId,
    activeEmployment,
    setActiveHospitalId,
    navItems,
    sidebarUserProfile,
    logout,
  } = useAuth();

  const resolvedWorkspaceNav = isAuthenticated ? navItems.workspaceNav : workspaceNav;
  const resolvedManagementNav = isAuthenticated ? navItems.managementNav : managementNav;
  const resolvedProfile = isAuthenticated ? sidebarUserProfile : userProfile;

  const [platformHospitals, setPlatformHospitals] = useState<Hospital[]>([]);
  const [hospitalsLoading, setHospitalsLoading] = useState(false);
  const [hospitalsLoaded, setHospitalsLoaded] = useState(false);

  useEffect(() => {
    if (!isAuthenticated || !isPlatformSuperAdmin) {
      setPlatformHospitals([]);
      setHospitalsLoaded(false);
      return;
    }

    const controller = new AbortController();
    setHospitalsLoading(true);
    setHospitalsLoaded(false);
    hospitalService
      .listHospitals({ page_size: 100, status: 'active' }, { signal: controller.signal })
      .then((res) => {
        const activeHospitals = res.results.filter((h) => h.status === 'active');
        setPlatformHospitals(activeHospitals);
        setHospitalsLoaded(true);
      })
      .catch((err) => {
        if (!isAbortError(err)) {
          setPlatformHospitals([]);
          setHospitalsLoaded(true);
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setHospitalsLoading(false);
        }
      });

    return () => controller.abort();
  }, [isAuthenticated, isPlatformSuperAdmin]);

  useEffect(() => {
    if (!isAuthenticated || !isPlatformSuperAdmin || !hospitalsLoaded) return;

    const isCurrentValid = activeHospitalId
      ? platformHospitals.some((h) => h.id === activeHospitalId)
      : false;

    if (!isCurrentValid) {
      if (platformHospitals.length > 0) {
        setActiveHospitalId(platformHospitals[0].id);
      } else if (activeHospitalId) {
        setActiveHospitalId('');
      }
    }
  }, [
    isAuthenticated,
    isPlatformSuperAdmin,
    hospitalsLoaded,
    platformHospitals,
    activeHospitalId,
    setActiveHospitalId,
  ]);

  return (
    <aside className="bg-white border-r border-[#eae8f1] flex flex-col w-[244px] h-full min-h-screen px-[14px] pt-[24px] pb-[20px] shrink-0 select-none">
      {/* Brand */}
      <div className="flex items-center gap-[10px] pb-[16px] px-[2px]">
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

      {/* Active Hospital Context Selector */}
      {isAuthenticated && isPlatformSuperAdmin && (
        <div className="mb-3 p-2.5 bg-[#f8f7fb] rounded-[8px] border border-[#eae8f1]">
          <div className="flex items-center gap-1.5 text-[9px] text-[#77778b] font-semibold uppercase tracking-wider mb-1">
            <Building2 className="w-3 h-3 text-[#6d4aff]" />
            <span>Active Hospital</span>
          </div>
          {hospitalsLoading ? (
            <p className="text-[11px] text-[#77778b]">Loading hospitals...</p>
          ) : platformHospitals.length > 0 ? (
            <select
              aria-label="Active Hospital"
              value={activeHospitalId ?? ''}
              onChange={(e) => setActiveHospitalId(e.target.value)}
              className="w-full text-[11px] font-medium text-[#202033] bg-white border border-[#dad7e8] rounded-[6px] px-2 py-1.5 focus:outline-none focus:ring-2 focus:ring-[#6d4aff]/25 focus:border-[#6d4aff]"
            >
              {platformHospitals.map((hosp) => (
                <option key={hosp.id} value={hosp.id}>
                  {hosp.name}
                </option>
              ))}
            </select>
          ) : (
            <p className="text-[11px] text-[#d95766]">No active hospitals available</p>
          )}
        </div>
      )}

      {isAuthenticated && !isPlatformSuperAdmin && employments.length > 0 && (
        <div className="mb-3 p-2.5 bg-[#f8f7fb] rounded-[8px] border border-[#eae8f1]">
          <div className="flex items-center gap-1.5 text-[9px] text-[#77778b] font-semibold uppercase tracking-wider mb-1">
            <Building2 className="w-3 h-3 text-[#6d4aff]" />
            <span>Active Hospital</span>
          </div>
          {employments.length > 1 ? (
            <select
              aria-label="Active Hospital"
              value={activeHospitalId ?? ''}
              onChange={(e) => setActiveHospitalId(e.target.value)}
              className="w-full text-[11px] font-medium text-[#202033] bg-white border border-[#dad7e8] rounded-[6px] px-2 py-1.5 focus:outline-none focus:ring-2 focus:ring-[#6d4aff]/25 focus:border-[#6d4aff]"
            >
              {employments.map((emp) => (
                <option key={emp.hospital_id} value={emp.hospital_id}>
                  {emp.hospital__name} ({emp.role})
                </option>
              ))}
            </select>
          ) : (
            <p className="text-[11px] font-semibold text-[#202033] truncate">
              {activeEmployment?.hospital__name}
            </p>
          )}
        </div>
      )}

      {/* Navigation Groups */}
      <div className="flex flex-col flex-1 overflow-y-auto pr-1">
        {resolvedWorkspaceNav.length > 0 && (
          <>
            <p className="font-semibold text-[#a2a0b0] text-[9px] tracking-wider uppercase px-[12px] py-[8px]">
              WORKSPACE
            </p>
            <div className="flex flex-col gap-[2px]">
              {resolvedWorkspaceNav.map((item) => (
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
          </>
        )}

        {resolvedManagementNav.length > 0 && (
          <>
            <div className="h-[12px] shrink-0" />
            <p className="font-semibold text-[#a2a0b0] text-[9px] tracking-wider uppercase px-[12px] py-[8px]">
              MANAGEMENT &amp; DEPARTMENTS
            </p>
            <div className="flex flex-col gap-[2px]">
              {resolvedManagementNav.map((item) => (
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
          </>
        )}
      </div>

      {/* Super Admin Quick Context Links */}
      {isPlatformSuperAdmin && (
        <div className="my-2 p-2 bg-[#f8f7fb] rounded-[8px] border border-[#eae8f1]">
          <div className="text-[9px] text-[#77778b] font-medium mb-1.5 px-0.5 uppercase">
            Super Admin Scope
          </div>
          <div className="grid grid-cols-2 gap-1 text-[10px]">
            <Link
              to="/platform"
              onClick={onNavigate}
              className="text-center py-1 rounded bg-[#6d4aff] text-white font-semibold"
            >
              Platform
            </Link>
            <Link
              to="/hospital"
              onClick={onNavigate}
              className="text-center py-1 rounded text-[#77778b] hover:bg-[#eee9ff] hover:text-[#6d4aff]"
            >
              Hospital
            </Link>
          </div>
        </div>
      )}

      {/* User profile footer + Logout */}
      <div className="border-t border-[#eae8f1] flex items-center justify-between gap-[8px] pt-[14px] px-[2px] shrink-0">
        <div className="flex items-center gap-[9px] min-w-0">
          <div className="w-[32px] h-[32px] rounded-full bg-[#eee9ff] text-[#6d4aff] font-semibold text-[12px] flex items-center justify-center shrink-0">
            {resolvedProfile.name.charAt(0).toUpperCase()}
          </div>
          <div className="flex flex-col gap-[1px] min-w-0">
            <p className="font-semibold text-[#202033] text-[11px] truncate leading-tight">
              {resolvedProfile.name}
            </p>
            <p className="font-normal text-[#77778b] text-[9px] truncate leading-tight">
              {resolvedProfile.email}
            </p>
          </div>
        </div>
        {isAuthenticated && (
          <button
            type="button"
            onClick={() => void logout()}
            title="Sign Out"
            aria-label="Sign Out"
            className="p-1.5 rounded-[7px] text-[#77778b] hover:text-red-600 hover:bg-red-50 transition-colors shrink-0"
          >
            <LogOut className="w-4 h-4" />
          </button>
        )}
      </div>
    </aside>
  );
};
