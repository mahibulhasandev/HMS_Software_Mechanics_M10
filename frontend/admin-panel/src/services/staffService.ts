import { getActiveHospitalId, getCsrfToken } from './authService';
import {
  DepartmentItem,
  DoctorDepartmentItem,
  DoctorProfileItem,
  CreateDoctorProfilePayload,
  EmployeeItem,
  OnboardStaffPayload,
  UpdateEmployeeStatusPayload,
} from '../types/staff';

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? '';

const STAFF_ENDPOINTS = {
  employees: `${API_BASE}/api/employees/`,
  onboard: `${API_BASE}/api/employees/onboard/`,
  approve: (id: string) => `${API_BASE}/api/employees/${id}/approve/`,
  reject: (id: string) => `${API_BASE}/api/employees/${id}/reject/`,
  updateStatus: (id: string) => `${API_BASE}/api/employees/${id}/status/`,
  departments: `${API_BASE}/api/departments/`,
  doctorDepartments: `${API_BASE}/api/doctor-departments/`,
  doctors: `${API_BASE}/api/doctors/`,
} as const;

export class StaffServiceError extends Error {
  statusCode?: number;
  fieldErrors?: Record<string, string>;

  constructor(
    message: string,
    options?: { statusCode?: number; fieldErrors?: Record<string, string> }
  ) {
    super(message);
    this.name = 'StaffServiceError';
    this.statusCode = options?.statusCode;
    this.fieldErrors = options?.fieldErrors;
  }
}

async function staffFetch<T>(url: string, init?: RequestInit, hospitalId?: string | null): Promise<T> {
  const resolvedHospitalId = (hospitalId ?? getActiveHospitalId() ?? '').trim();
  if (!resolvedHospitalId) {
    throw new StaffServiceError(
      'No active hospital selected. Please select an authorized hospital before continuing.',
      { statusCode: 400 }
    );
  }

  const headers = new Headers(init?.headers);
  if (!headers.has('Content-Type') && init?.body) {
    headers.set('Content-Type', 'application/json');
  }
  headers.set('X-Hospital-ID', resolvedHospitalId);

  const method = (init?.method || 'GET').toUpperCase();
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    const csrf = getCsrfToken();
    if (csrf) {
      headers.set('X-CSRFToken', csrf);
    }
  }

  let response: Response;
  try {
    response = await fetch(url, {
      credentials: 'include',
      ...init,
      headers,
    });
  } catch (err) {
    if (err instanceof Error && err.name === 'AbortError') {
      throw err;
    }
    throw new StaffServiceError('Network error while communicating with the server.');
  }

  const payload = await response.json().catch(() => null);

  if (!response.ok) {
    const fieldErrors: Record<string, string> = {};
    let message = `Request failed (${response.status}).`;

    if (payload && typeof payload === 'object') {
      const record = payload as Record<string, unknown>;
      if (typeof record.detail === 'string') {
        message = record.detail;
      } else if (typeof record.message === 'string') {
        message = record.message;
      } else if (Array.isArray(record.non_field_errors) && typeof record.non_field_errors[0] === 'string') {
        message = record.non_field_errors[0];
      } else {
        for (const [k, v] of Object.entries(record)) {
          const txt = Array.isArray(v) ? String(v[0]) : String(v);
          fieldErrors[k] = txt;
        }
        const first = Object.values(fieldErrors)[0];
        if (first) message = first;
      }
    }

    throw new StaffServiceError(message, {
      statusCode: response.status,
      fieldErrors: Object.keys(fieldErrors).length ? fieldErrors : undefined,
    });
  }

  return payload as T;
}

function unwrapList<T>(data: T[] | { results: T[] }): T[] {
  if (Array.isArray(data)) return data;
  if (data && Array.isArray(data.results)) return data.results;
  return [];
}

export const staffService = {
  async listEmployees(hospitalId?: string | null): Promise<EmployeeItem[]> {
    const res = await staffFetch<EmployeeItem[] | { results: EmployeeItem[] }>(
      STAFF_ENDPOINTS.employees,
      { method: 'GET' },
      hospitalId
    );
    return unwrapList(res);
  },

  async listDepartments(hospitalId?: string | null): Promise<DepartmentItem[]> {
    const res = await staffFetch<DepartmentItem[] | { results: DepartmentItem[] }>(
      STAFF_ENDPOINTS.departments,
      { method: 'GET' },
      hospitalId
    );
    return unwrapList(res);
  },

  async listDoctorDepartments(hospitalId?: string | null): Promise<DoctorDepartmentItem[]> {
    const res = await staffFetch<DoctorDepartmentItem[] | { results: DoctorDepartmentItem[] }>(
      STAFF_ENDPOINTS.doctorDepartments,
      { method: 'GET' },
      hospitalId
    );
    return unwrapList(res);
  },

  async listDoctorProfiles(hospitalId?: string | null): Promise<DoctorProfileItem[]> {
    const res = await staffFetch<DoctorProfileItem[] | { results: DoctorProfileItem[] }>(
      `${STAFF_ENDPOINTS.doctors}?include_inactive=true`,
      { method: 'GET' },
      hospitalId
    );
    return unwrapList(res);
  },

  async createDoctorProfile(
    payload: CreateDoctorProfilePayload,
    hospitalId?: string | null
  ): Promise<DoctorProfileItem> {
    return staffFetch<DoctorProfileItem>(
      STAFF_ENDPOINTS.doctors,
      { method: 'POST', body: JSON.stringify(payload) },
      hospitalId
    );
  },

  async onboardStaff(
    payload: OnboardStaffPayload,
    hospitalId?: string | null
  ): Promise<{ message: string; employee: EmployeeItem }> {
    return staffFetch<{ message: string; employee: EmployeeItem }>(
      STAFF_ENDPOINTS.onboard,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
      hospitalId
    );
  },

  async approveEmployee(
    id: string,
    hospitalId?: string | null
  ): Promise<{ message: string; employee: EmployeeItem }> {
    return staffFetch<{ message: string; employee: EmployeeItem }>(
      STAFF_ENDPOINTS.approve(id),
      { method: 'POST' },
      hospitalId
    );
  },

  async rejectEmployee(
    id: string,
    hospitalId?: string | null
  ): Promise<{ message: string; employee: EmployeeItem }> {
    return staffFetch<{ message: string; employee: EmployeeItem }>(
      STAFF_ENDPOINTS.reject(id),
      { method: 'POST' },
      hospitalId
    );
  },

  async updateEmployeeStatus(
    id: string,
    payload: UpdateEmployeeStatusPayload,
    hospitalId?: string | null
  ): Promise<{ message: string; employee: EmployeeItem }> {
    return staffFetch<{ message: string; employee: EmployeeItem }>(
      STAFF_ENDPOINTS.updateStatus(id),
      {
        method: 'PATCH',
        body: JSON.stringify(payload),
      },
      hospitalId
    );
  },
};
