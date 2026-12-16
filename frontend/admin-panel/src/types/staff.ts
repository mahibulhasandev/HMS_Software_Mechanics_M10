import { AuthUser, EmployeeRole } from './auth';

export type EmploymentStatus = 'active' | 'on_leave' | 'suspended' | 'resigned' | 'terminated';
export type ApprovalStatus = 'pending' | 'approved' | 'rejected';

export interface DepartmentItem {
  id: string;
  hospital: string;
  hospital_name: string;
  name: string;
  code: string;
  department_type: string;
  description: string;
  is_active: boolean;
}

export interface DoctorDepartmentItem {
  id: string;
  hospital_id: string;
  name: string;
  description: string;
  is_active: boolean;
}

export interface DoctorProfileItem {
  id: string;
  hospital: string;
  department: string;
  employee: string | null;
  doctor_code: string;
  first_name: string;
  last_name: string;
  gender: 'male' | 'female' | 'other';
  phone: string;
  email: string;
  status: 'active' | 'inactive' | 'on_leave' | 'suspended';
}

export interface CreateDoctorProfilePayload {
  employee: string;
  department: string;
  doctor_code: string;
  first_name: string;
  last_name: string;
  gender: DoctorProfileItem['gender'];
  phone: string;
}

export interface EmployeeItem {
  id: string;
  user: string;
  user_details: AuthUser;
  hospital: string;
  hospital_name: string;
  department: string | null;
  department_name: string | null;
  employee_id: string;
  designation: string;
  role: EmployeeRole;
  joining_date: string;
  employment_status: EmploymentStatus;
  approval_status: ApprovalStatus;
  approved_by: string | null;
  approved_by_name: string | null;
  approved_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface OnboardStaffPayload {
  first_name: string;
  last_name: string;
  email: string | null;
  phone: string | null;
  password: string;
  employee_id: string;
  designation: string;
  role: Exclude<EmployeeRole, 'hospital_admin'>;
  department: string | null;
  auto_approve: boolean;
}

export interface UpdateEmployeeStatusPayload {
  employment_status?: EmploymentStatus;
  designation?: string;
  department?: string | null;
  role?: EmployeeRole;
}
