import {
  MetricCardData,
  ChartMonthData,
  ActivityItem,
  HospitalRecord,
  AppointmentRecord,
  QuickActionItem,
  UserProfile,
  NavigationItem,
} from '../types';

export const platformUserProfile: UserProfile = {
  name: 'Platform Super Admin',
  email: 'admin@hms.local',
  roleTitle: 'Platform Super Admin',
  role: 'PLATFORM_SUPER_ADMIN',
};

export const hospitalUserProfile: UserProfile = {
  name: 'Hospital Admin',
  email: 'admin@hms.local',
  roleTitle: 'Hospital Admin',
  role: 'HOSPITAL_ADMIN',
  hospitalName: 'Alpha Medical Center',
};

export const platformWorkspaceNav: NavigationItem[] = [
  { id: 'dashboard', label: 'Dashboard', path: '/platform' },
  { id: 'hospitals', label: 'Hospitals', path: '/platform/hospitals' },
  { id: 'employees', label: 'Employees', path: '/platform/employees' },
  { id: 'doctors', label: 'Doctors', path: '/platform/doctors' },
  { id: 'patients', label: 'Patients', path: '/platform/patients' },
  { id: 'departments', label: 'Departments', path: '/platform/departments' },
  { id: 'appointments', label: 'Appointments', path: '/platform/appointments' },
  { id: 'reports', label: 'Reports', path: '/platform/reports' },
];

export const platformManagementNav: NavigationItem[] = [
  { id: 'platform-users', label: 'Platform Users', path: '/platform/users' },
  { id: 'settings', label: 'Settings', path: '/platform/settings' },
];

export const hospitalWorkspaceNav: NavigationItem[] = [
  { id: 'dashboard', label: 'Dashboard', path: '/hospital' },
  { id: 'hospital-profile', label: 'Hospital Profile', path: '/hospital/profile' },
  { id: 'employees', label: 'Employees', path: '/hospital/employees' },
  { id: 'doctors', label: 'Doctors', path: '/hospital/doctors' },
  { id: 'patients', label: 'Patients', path: '/hospital/patients' },
  { id: 'departments', label: 'Departments', path: '/hospital/departments' },
  { id: 'appointments', label: 'Appointments', path: '/hospital/appointments' },
  { id: 'reports', label: 'Reports', path: '/hospital/reports' },
];

export const hospitalManagementNav: NavigationItem[] = [
  { id: 'roles-permissions', label: 'Roles & Permissions', path: '/hospital/roles' },
  { id: 'settings', label: 'Settings', path: '/hospital/settings' },
];

export const platformMetrics: MetricCardData[] = [
  { id: 'total-hospitals', label: 'Total Hospitals', value: '248', change: '↗ 12.4% this month', isPositive: true },
  { id: 'active-hospitals', label: 'Active Hospitals', value: '216', change: '↗ 8.1% this month', isPositive: true },
  { id: 'total-employees', label: 'Total Employees', value: '8,420', change: '↗ 6.3% this month', isPositive: true },
  { id: 'platform-users', label: 'Platform Users', value: '34', change: '↗ 3 new this week', isPositive: true },
];

export const hospitalMetrics: MetricCardData[] = [
  { id: 'total-employees', label: 'Total Employees', value: '186', change: '↗ 8.2% this month', isPositive: true },
  { id: 'doctors', label: 'Doctors', value: '42', change: '↗ 4.5% this month', isPositive: true },
  { id: 'registered-patients', label: 'Registered Patients', value: '12,480', change: '↗ 12.1% this month', isPositive: true },
  { id: 'appointments-today', label: 'Appointments Today', value: '128', change: '↗ 9.4% today', isPositive: true },
];

export const default12MonthsChart: ChartMonthData[] = [
  { month: 'Jan', heightPx: 38 },
  { month: 'Feb', heightPx: 55 },
  { month: 'Mar', heightPx: 46 },
  { month: 'Apr', heightPx: 70 },
  { month: 'May', heightPx: 62 },
  { month: 'Jun', heightPx: 82 },
  { month: 'Jul', heightPx: 66 },
  { month: 'Aug', heightPx: 94 },
  { month: 'Sep', heightPx: 75 },
  { month: 'Oct', heightPx: 110, isHighlighted: true }, // October bar highlighted in purple #6d4aff
  { month: 'Nov', heightPx: 87 },
  { month: 'Dec', heightPx: 124 },
];

export const platformRecentActivities: ActivityItem[] = [
  { id: '1', title: 'New hospital registered', subtitle: 'Green Life Hospital', time: '12 min ago', isRecent: true },
  { id: '2', title: 'Hospital activated', subtitle: 'City Medical Center', time: '1 hour ago', isRecent: false },
  { id: '3', title: 'Admin account created', subtitle: 'North Care Hospital', time: '3 hours ago', isRecent: false },
  { id: '4', title: 'Hospital profile updated', subtitle: 'Sunrise Hospital', time: 'Yesterday', isRecent: false },
];

export const hospitalRecentActivities: ActivityItem[] = [
  { id: '1', title: 'New patient registered', subtitle: 'Patient #PT-1048', time: '12 min ago', isRecent: true },
  { id: '2', title: 'Appointment completed', subtitle: 'Dr. Sarah Ahmed', time: '35 min ago', isRecent: false },
  { id: '3', title: 'New employee added', subtitle: 'Nurse · ICU', time: '2 hours ago', isRecent: false },
  { id: '4', title: 'Prescription dispensed', subtitle: 'RX-20841', time: '3 hours ago', isRecent: false },
];

export const platformRecentHospitals: HospitalRecord[] = [
  { id: '1', hospital: 'Green Life Hospital', status: 'Active', plan: 'Premium' },
  { id: '2', hospital: 'City Medical Center', status: 'Active', plan: 'Standard' },
  { id: '3', hospital: 'North Care Hospital', status: 'Pending', plan: 'Standard' },
];

export const hospitalUpcomingAppointments: AppointmentRecord[] = [
  { id: '1', patient: 'Ayesha Rahman', doctor: 'Dr. Sarah Ahmed', time: '09:30 AM' },
  { id: '2', patient: 'Tanvir Hasan', doctor: 'Dr. Mahmud Karim', time: '10:15 AM' },
  { id: '3', patient: 'Nusrat Jahan', doctor: 'Dr. Rafiq Islam', time: '11:00 AM' },
];

export const platformQuickActions: QuickActionItem[] = [
  { id: '1', label: 'Register Hospital', isPrimary: true, actionKey: 'register-hospital' },
  { id: '2', label: 'Manage Admins', isPrimary: false, actionKey: 'manage-admins' },
  { id: '3', label: 'Review Requests', isPrimary: false, actionKey: 'review-requests' },
  { id: '4', label: 'Platform Settings', isPrimary: false, actionKey: 'platform-settings' },
];

export const hospitalQuickActions: QuickActionItem[] = [
  { id: '1', label: 'Add Employee', isPrimary: true, actionKey: 'add-employee' },
  { id: '2', label: 'Register Patient', isPrimary: false, actionKey: 'register-patient' },
  { id: '3', label: 'Manage Departments', isPrimary: false, actionKey: 'manage-departments' },
  { id: '4', label: 'View Reports', isPrimary: false, actionKey: 'view-reports' },
];
