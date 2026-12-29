export type EmployeeRole =
  | 'hospital_admin'
  | 'doctor'
  | 'nurse'
  | 'receptionist'
  | 'pharmacist'
  | 'lab_technician'
  | 'accountant'
  | 'blood_bank_staff'
  | 'general_staff';

export interface AuthUser {
  id: string;
  email: string | null;
  phone: string | null;
  first_name: string;
  last_name: string;
  full_name: string;
  is_active: boolean;
  is_superuser: boolean;
  date_joined: string;
}

export interface EmploymentSummary {
  id?: string;
  hospital_id: string;
  hospital__name: string;
  hospital__status?: string;
  department__name?: string | null;
  employee_id?: string;
  designation: string;
  role: EmployeeRole;
  employment_status?: string;
  approval_status?: string;
}

export interface LoginResponse {
  message: string;
  user: AuthUser;
  employments: EmploymentSummary[];
}

export interface MeResponse {
  user: AuthUser;
  employments: EmploymentSummary[];
}

export type PortalKey =
  | 'platform'
  | 'hospital'
  | 'doctor'
  | 'doctors'
  | 'clinic'
  | 'patients'
  | 'diagnostic'
  | 'pharmacy'
  | 'accounting';
