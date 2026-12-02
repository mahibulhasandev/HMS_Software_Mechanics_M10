import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { authService } from '../services/authService';
import { AuthUser, EmployeeRole, EmploymentSummary, PortalKey } from '../types/auth';
import { NavigationItem, UserProfile } from '../types';

const ACTIVE_HOSPITAL_STORAGE_KEY = 'hms_active_hospital_id';

interface AuthContextValue {
  user: AuthUser | null;
  employments: EmploymentSummary[];
  activeEmployment: EmploymentSummary | null;
  activeHospitalId: string | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  isPlatformSuperAdmin: boolean;
  authorizedPortals: PortalKey[];
  defaultRoute: string;
  navItems: { workspaceNav: NavigationItem[]; managementNav: NavigationItem[] };
  sidebarUserProfile: UserProfile;
  setActiveHospitalId: (hospitalId: string) => void;
  login: (identifier: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refreshSession: () => Promise<void>;
  getHospitalHeaders: () => Record<string, string>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

function filterActiveEmployments(list: EmploymentSummary[]): EmploymentSummary[] {
  return list.filter(
    (emp) =>
      (!emp.approval_status || emp.approval_status === 'approved') &&
      (!emp.employment_status || emp.employment_status === 'active')
  );
}

function resolvePortalsForRole(role: EmployeeRole | null, isSuperUser: boolean): PortalKey[] {
  const portals = new Set<PortalKey>();
  if (isSuperUser) {
    portals.add('platform');
    portals.add('hospital');
    portals.add('doctor');
    portals.add('clinic');
    portals.add('patients');
    portals.add('diagnostic');
    portals.add('pharmacy');
    portals.add('accounting');
    return Array.from(portals);
  }

  switch (role) {
    case 'hospital_admin':
      portals.add('hospital');
      portals.add('doctor');
      portals.add('clinic');
      portals.add('patients');
      portals.add('diagnostic');
      portals.add('pharmacy');
      portals.add('accounting');
      break;
    case 'doctor':
      portals.add('doctor');
      portals.add('diagnostic');
      portals.add('clinic');
      portals.add('patients');
      break;
    case 'nurse':
      portals.add('diagnostic');
      break;
    case 'receptionist':
      portals.add('clinic');
      portals.add('patients');
      break;
    case 'lab_technician':
      portals.add('diagnostic');
      break;
    case 'pharmacist':
      portals.add('pharmacy');
      break;
    case 'accountant':
      portals.add('accounting');
      break;
    default:
      break;
  }

  return Array.from(portals);
}

function resolveDefaultRoute(portals: PortalKey[], isSuperUser: boolean): string {
  if (isSuperUser) return '/platform';
  if (portals.includes('hospital')) return '/hospital';
  if (portals.includes('doctor')) return '/doctor';
  if (portals.includes('clinic')) return '/clinic';
  if (portals.includes('diagnostic')) return '/diagnostic';
  if (portals.includes('pharmacy')) return '/pharmacy';
  if (portals.includes('accounting')) return '/accounting';
  if (portals.includes('patients')) return '/patients';
  return '/unauthorized';
}

const PORTAL_NAV_CONFIG: Record<PortalKey, { group: 'workspace' | 'management'; item: NavigationItem }> = {
  platform: {
    group: 'workspace',
    item: { id: 'portal-platform', label: 'Platform Overview', path: '/platform' },
  },
  hospital: {
    group: 'workspace',
    item: { id: 'portal-hospital', label: 'Hospital Dashboard', path: '/hospital' },
  },
  doctor: {
    group: 'workspace',
    item: { id: 'portal-doctor', label: 'Doctor Portal', path: '/doctor' },
  },
  clinic: {
    group: 'workspace',
    item: { id: 'portal-clinic', label: 'Clinic & Queue', path: '/clinic' },
  },
  patients: {
    group: 'workspace',
    item: { id: 'portal-patients', label: 'Patient Management', path: '/patients' },
  },
  diagnostic: {
    group: 'management',
    item: { id: 'portal-diagnostic', label: 'Diagnostic Lab', path: '/diagnostic' },
  },
  pharmacy: {
    group: 'management',
    item: { id: 'portal-pharmacy', label: 'Pharmacy', path: '/pharmacy' },
  },
  accounting: {
    group: 'management',
    item: { id: 'portal-accounting', label: 'Accounting & Billing', path: '/accounting' },
  },
};

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [employments, setEmployments] = useState<EmploymentSummary[]>([]);
  const [activeHospitalId, setActiveHospitalIdState] = useState<string | null>(() => {
    if (typeof window === 'undefined') return null;
    return window.localStorage.getItem(ACTIVE_HOSPITAL_STORAGE_KEY);
  });
  const [isLoading, setIsLoading] = useState<boolean>(true);

  const syncSelectedHospital = useCallback(
    (validEmployments: EmploymentSummary[], currentId: string | null, isSuperUser: boolean) => {
      if (validEmployments.length === 0) {
        if (isSuperUser && currentId && currentId.trim()) {
          const trimmed = currentId.trim();
          setActiveHospitalIdState(trimmed);
          if (typeof window !== 'undefined') {
            window.localStorage.setItem(ACTIVE_HOSPITAL_STORAGE_KEY, trimmed);
          }
          return;
        }
        setActiveHospitalIdState(null);
        if (typeof window !== 'undefined') {
          window.localStorage.removeItem(ACTIVE_HOSPITAL_STORAGE_KEY);
        }
        return;
      }

      const match = currentId
        ? validEmployments.find((emp) => emp.hospital_id === currentId)
        : undefined;
      const nextId = match ? match.hospital_id : validEmployments[0].hospital_id;
      setActiveHospitalIdState(nextId);
      if (typeof window !== 'undefined') {
        window.localStorage.setItem(ACTIVE_HOSPITAL_STORAGE_KEY, nextId);
      }
    },
    []
  );

  const refreshSession = useCallback(async () => {
    setIsLoading(true);
    try {
      const me = await authService.getMe();
      if (!me) {
        setUser(null);
        setEmployments([]);
        syncSelectedHospital([], null, false);
        return;
      }
      const activeList = filterActiveEmployments(me.employments);
      setUser(me.user);
      setEmployments(activeList);
      const savedId = typeof window !== 'undefined' ? window.localStorage.getItem(ACTIVE_HOSPITAL_STORAGE_KEY) : null;
      syncSelectedHospital(activeList, savedId, Boolean(me.user?.is_superuser));
    } catch {
      setUser(null);
      setEmployments([]);
    } finally {
      setIsLoading(false);
    }
  }, [syncSelectedHospital]);

  useEffect(() => {
    refreshSession();
  }, [refreshSession]);

  const setActiveHospitalId = useCallback(
    (hospitalId: string) => {
      const isSuperUser = Boolean(user?.is_superuser);
      if (isSuperUser) {
        const trimmed = hospitalId.trim();
        if (!trimmed) {
          setActiveHospitalIdState(null);
          if (typeof window !== 'undefined') {
            window.localStorage.removeItem(ACTIVE_HOSPITAL_STORAGE_KEY);
          }
          return;
        }
        setActiveHospitalIdState(trimmed);
        if (typeof window !== 'undefined') {
          window.localStorage.setItem(ACTIVE_HOSPITAL_STORAGE_KEY, trimmed);
        }
        return;
      }

      const valid = employments.some((emp) => emp.hospital_id === hospitalId);
      if (!valid) return;
      setActiveHospitalIdState(hospitalId);
      if (typeof window !== 'undefined') {
        window.localStorage.setItem(ACTIVE_HOSPITAL_STORAGE_KEY, hospitalId);
      }
    },
    [employments, user]
  );

  const login = useCallback(
    async (identifier: string, password: string) => {
      const res = await authService.login(identifier, password);
      const activeList = filterActiveEmployments(res.employments);
      setUser(res.user);
      setEmployments(activeList);
      const savedId = typeof window !== 'undefined' ? window.localStorage.getItem(ACTIVE_HOSPITAL_STORAGE_KEY) : null;
      syncSelectedHospital(activeList, savedId, Boolean(res.user?.is_superuser));
    },
    [syncSelectedHospital]
  );

  const logout = useCallback(async () => {
    try {
      await authService.logout();
    } finally {
      setUser(null);
      setEmployments([]);
      setActiveHospitalIdState(null);
      if (typeof window !== 'undefined') {
        window.localStorage.removeItem(ACTIVE_HOSPITAL_STORAGE_KEY);
      }
    }
  }, []);

  const activeEmployment = useMemo(
    () => employments.find((emp) => emp.hospital_id === activeHospitalId) ?? null,
    [employments, activeHospitalId]
  );

  const isPlatformSuperAdmin = Boolean(user?.is_superuser);

  const authorizedPortals = useMemo(
    () => resolvePortalsForRole(activeEmployment?.role ?? null, isPlatformSuperAdmin),
    [activeEmployment, isPlatformSuperAdmin]
  );

  const defaultRoute = useMemo(
    () => resolveDefaultRoute(authorizedPortals, isPlatformSuperAdmin),
    [authorizedPortals, isPlatformSuperAdmin]
  );

  const navItems = useMemo(() => {
    const workspaceNav: NavigationItem[] = [];
    const managementNav: NavigationItem[] = [];

    for (const portal of authorizedPortals) {
      const cfg = PORTAL_NAV_CONFIG[portal];
      if (cfg.group === 'workspace') {
        workspaceNav.push(cfg.item);
      } else {
        managementNav.push(cfg.item);
      }
    }

    if (authorizedPortals.includes('hospital')) {
      managementNav.unshift({
        id: 'hospital-employees',
        label: 'Staff Management',
        path: '/hospital/employees',
      });
    }

    if (isPlatformSuperAdmin) {
      managementNav.unshift({
        id: 'portal-hospitals',
        label: 'Hospitals Registry',
        path: '/platform/hospitals',
      });
    }

    return { workspaceNav, managementNav };
  }, [authorizedPortals, isPlatformSuperAdmin]);

  const sidebarUserProfile: UserProfile = useMemo(() => {
    const displayName = user?.full_name || user?.email || 'HMS Staff';
    const roleTitle = isPlatformSuperAdmin
      ? 'Platform Super Admin'
      : activeEmployment?.designation || activeEmployment?.role || 'Staff';

    return {
      name: displayName,
      email: user?.email || '',
      roleTitle,
      role: isPlatformSuperAdmin ? 'PLATFORM_SUPER_ADMIN' : 'HOSPITAL_ADMIN',
      hospitalName: activeEmployment?.hospital__name,
    };
  }, [user, isPlatformSuperAdmin, activeEmployment]);

  const getHospitalHeaders = useCallback((): Record<string, string> => {
    return activeHospitalId ? { 'X-Hospital-ID': activeHospitalId } : {};
  }, [activeHospitalId]);

  const value: AuthContextValue = {
    user,
    employments,
    activeEmployment,
    activeHospitalId,
    isAuthenticated: Boolean(user),
    isLoading,
    isPlatformSuperAdmin,
    authorizedPortals,
    defaultRoute,
    navItems,
    sidebarUserProfile,
    setActiveHospitalId,
    login,
    logout,
    refreshSession,
    getHospitalHeaders,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
};

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return ctx;
}
