import type { EmployeeRole } from './auth';
export * from './hospital';

export type UserRole = 'PLATFORM_SUPER_ADMIN' | 'HOSPITAL_ADMIN' | EmployeeRole;

export interface UserProfile {
  name: string;
  email: string;
  roleTitle: string;
  role: UserRole;
  avatarUrl?: string;
  hospitalName?: string;
}

export interface NavigationItem {
  id: string;
  label: string;
  path: string;
  icon?: string;
}

export interface MetricCardData {
  id: string;
  label: string;
  value: string | number;
  change: string;
  isPositive?: boolean;
}

export interface ChartMonthData {
  month: string;
  heightPx: number; // Height based on Figma spec: 38px, 55px, etc.
  isHighlighted?: boolean; // Highlighted bar in purple #6d4aff
  value?: number;
}

export interface ActivityItem {
  id: string;
  title: string;
  subtitle: string;
  time: string;
  isRecent?: boolean; // #6d4aff dot vs muted dot #b9b5c9
}

export interface HospitalRecord {
  id: string;
  hospital: string;
  status: 'Active' | 'Pending' | 'Suspended';
  plan: 'Premium' | 'Standard' | 'Enterprise';
}

export interface AppointmentRecord {
  id: string;
  patient: string;
  doctor: string;
  time: string;
}

export interface QuickActionItem {
  id: string;
  label: string;
  isPrimary?: boolean;
  actionKey: string;
}
