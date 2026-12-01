/**
 * Canonical Hospital domain types matching the Django REST Framework backend:
 * - apps/hospitals/models.py (Hospital, Hospital.Status)
 * - apps/hospitals/serializers.py (PlatformHospitalSerializer, HospitalProfileSerializer)
 * - apps/hospitals/views.py (PlatformHospitalViewSet, HospitalProfileView)
 */

export type HospitalStatus = 'active' | 'inactive' | 'suspended';

export interface Hospital {
  id: string;
  registration_number: string | null;
  name: string;
  address: string;
  phone: string;
  email: string;
  status: HospitalStatus;
  timezone: string;
  created_at: string;
  updated_at: string;
}

/**
 * Payload accepted by POST /api/platform/hospitals/
 * Matches PlatformHospitalSerializer (id, created_at, updated_at are read-only).
 */
export interface HospitalCreatePayload {
  registration_number?: string | null;
  name: string;
  address: string;
  phone: string;
  email: string;
  status?: HospitalStatus;
  timezone?: string;
}

/**
 * Payload accepted by PATCH / PUT /api/admin/hospital-profile/
 * Matches HospitalProfileSerializer editable fields ONLY.
 * Protected fields (id, registration_number, status, created_at, updated_at)
 * are strictly omitted and never editable in the profile edit flow.
 */
export interface HospitalProfileUpdatePayload {
  name: string;
  address: string;
  phone: string;
  email: string;
  timezone: string;
}

export type HospitalOrderingField =
  | 'name'
  | '-name'
  | 'registration_number'
  | '-registration_number'
  | 'created_at'
  | '-created_at'
  | 'status'
  | '-status';

export interface HospitalListParams {
  search?: string;
  status?: HospitalStatus | '';
  timezone?: string;
  ordering?: HospitalOrderingField;
  page?: number;
  page_size?: number;
}

export interface PaginatedResponse<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
  page: number;
  page_size: number;
  total_pages: number;
}

export interface HospitalActionResponse {
  message: string;
  hospital: Hospital;
}

export interface ServiceValidationError {
  message: string;
  fieldErrors?: Partial<Record<keyof HospitalCreatePayload | 'non_field_errors', string>>;
  statusCode?: number;
}

