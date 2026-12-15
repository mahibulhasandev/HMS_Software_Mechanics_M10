import { EmployeeRole, EmploymentSummary, PortalKey } from '../types/auth';
import { UserRole } from '../types';

export function resolvePortalsForRole(role: EmployeeRole | null, isSuperUser: boolean): PortalKey[];
export function resolveDefaultRoute(portals: PortalKey[], isSuperUser: boolean): string;
export function resolveSidebarUserRole(
  activeEmployment: Pick<EmploymentSummary, 'role'> | null | undefined,
  isPlatformSuperAdmin: boolean
): UserRole;
export function canAccessRoute(
  allowedRoles: EmployeeRole[] | undefined,
  currentRole: EmployeeRole | null,
  isPlatformSuperAdmin: boolean
): boolean;
export function canManageDoctorsForRole(
  role: EmployeeRole | null,
  isPlatformSuperAdmin: boolean
): boolean;
