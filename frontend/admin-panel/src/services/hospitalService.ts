import {
  Hospital,
  HospitalActionResponse,
  HospitalCreatePayload,
  HospitalListParams,
  HospitalProfileUpdatePayload,
  PaginatedResponse,
  ServiceValidationError,
} from '../types';
import { getActiveHospitalId, getCsrfToken } from './authService';

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? '';

const ENDPOINTS = {
  platformHospitals: `${API_BASE}/api/platform/hospitals/`,
  platformHospitalDetail: (id: string) => `${API_BASE}/api/platform/hospitals/${id}/`,
  activateHospital: (id: string) => `${API_BASE}/api/platform/hospitals/${id}/activate/`,
  suspendHospital: (id: string) => `${API_BASE}/api/platform/hospitals/${id}/suspend/`,
  assignHospitalAdmin: (id: string) => `${API_BASE}/api/platform/hospitals/${id}/assign-admin/`,
  hospitalProfile: `${API_BASE}/api/admin/hospital-profile/`,
} as const;

export interface AssignInitialAdminPayload {
  first_name: string;
  last_name?: string;
  email?: string | null;
  phone?: string | null;
  password: string;
  employee_id: string;
  designation?: string;
}

export interface AssignInitialAdminResponse {
  message: string;
  employee: {
    id: string;
    employee_id: string;
    role: string;
    designation: string;
    approval_status: string;
    employment_status: string;
    user_details?: {
      id: string;
      email: string | null;
      phone: string | null;
      full_name: string;
    };
  };
}

export class HospitalServiceError extends Error {
  fieldErrors?: ServiceValidationError['fieldErrors'];
  statusCode?: number;
  isAuthError: boolean;

  constructor(
    message: string,
    options?: {
      fieldErrors?: ServiceValidationError['fieldErrors'];
      statusCode?: number;
    }
  ) {
    super(message);
    this.name = 'HospitalServiceError';
    this.fieldErrors = options?.fieldErrors;
    this.statusCode = options?.statusCode;
    this.isAuthError = options?.statusCode === 401 || options?.statusCode === 403;
  }
}

export function isAbortError(err: unknown): boolean {
  return err instanceof DOMException && err.name === 'AbortError';
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (!headers.has('Content-Type') && init?.body) {
    headers.set('Content-Type', 'application/json');
  }
  if (url.includes('/api/admin/') && !headers.has('X-Hospital-ID')) {
    const activeHospitalId = getActiveHospitalId();
    if (activeHospitalId) {
      headers.set('X-Hospital-ID', activeHospitalId);
    }
  }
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
    if (isAbortError(err)) throw err;
    throw new HospitalServiceError('Unable to reach the server. Please check your connection.');
  }

  const payload = await response.json().catch(() => null);

  if (!response.ok) {
    const fieldErrors: Record<string, string> = {};
    let message =
      response.status === 401
        ? 'Authentication required (401). Please sign in with an active session.'
        : response.status === 403
        ? 'Access denied (403). Platform Super Admin authentication is required.'
        : `Request failed (${response.status})`;

    if (Array.isArray(payload)) {
      if (payload.length > 0) {
        message = String(payload[0]);
      }
    } else if (payload && typeof payload === 'object') {
      const record = payload as Record<string, unknown>;
      if (typeof record.detail === 'string' && record.detail.trim()) {
        message =
          response.status === 401 || response.status === 403
            ? `${record.detail} (${response.status})`
            : record.detail;
      } else if (typeof record.message === 'string' && record.message.trim()) {
        message = record.message;
      } else {
        for (const [key, val] of Object.entries(record)) {
          const text = Array.isArray(val) ? String(val[0]) : String(val);
          fieldErrors[key] = text;
        }
        const firstErr = Object.values(fieldErrors)[0];
        if (typeof firstErr === 'string' && firstErr) {
          message = firstErr;
        }
      }
    }

    throw new HospitalServiceError(message, {
      fieldErrors: Object.keys(fieldErrors).length
        ? (fieldErrors as ServiceValidationError['fieldErrors'])
        : undefined,
      statusCode: response.status,
    });
  }

  return payload as T;
}

function paginateItems<T>(items: T[], page = 1, pageSize = 5): PaginatedResponse<T> {
  const safePageSize = Math.max(1, pageSize);
  const totalPages = Math.max(1, Math.ceil(items.length / safePageSize));
  const safePage = Math.min(Math.max(1, page), totalPages);
  const start = (safePage - 1) * safePageSize;

  return {
    count: items.length,
    next: safePage < totalPages ? `?page=${safePage + 1}` : null,
    previous: safePage > 1 ? `?page=${safePage - 1}` : null,
    results: items.slice(start, start + safePageSize),
    page: safePage,
    page_size: safePageSize,
    total_pages: totalPages,
  };
}

export interface RequestOptions {
  signal?: AbortSignal;
}

export const hospitalService = {
  isMockMode: false,

  async listHospitals(
    params: HospitalListParams = {},
    options: RequestOptions = {}
  ): Promise<PaginatedResponse<Hospital>> {
    const page = params.page ?? 1;
    const requestedPageSize = params.page_size ?? 5;

    const searchParams = new URLSearchParams();
    if (params.search?.trim()) searchParams.set('search', params.search.trim());
    if (params.status) searchParams.set('status', params.status);
    if (params.timezone) searchParams.set('timezone', params.timezone);
    if (params.ordering) searchParams.set('ordering', params.ordering);

    const query = searchParams.toString();
    const url = query ? `${ENDPOINTS.platformHospitals}?${query}` : ENDPOINTS.platformHospitals;
    const data = await requestJson<
      Hospital[] | { count: number; next: string | null; previous: string | null; results: Hospital[] }
    >(url, { signal: options.signal });

    if (Array.isArray(data)) {
      return paginateItems(data, page, requestedPageSize);
    }

    const effectivePageSize =
      data.next !== null && data.results.length > 0
        ? data.results.length
        : data.previous === null
        ? Math.max(1, data.results.length)
        : requestedPageSize;
    const totalPages =
      data.next === null
        ? data.previous === null
          ? 1
          : page
        : Math.max(page, Math.ceil(data.count / effectivePageSize));

    return {
      ...data,
      page,
      page_size: effectivePageSize,
      total_pages: totalPages,
    };
  },

  async getHospital(id: string, options: RequestOptions = {}): Promise<Hospital> {
    return requestJson<Hospital>(ENDPOINTS.platformHospitalDetail(id), {
      signal: options.signal,
    });
  },

  async createHospital(payload: HospitalCreatePayload): Promise<Hospital> {
    return requestJson<Hospital>(ENDPOINTS.platformHospitals, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async updateHospitalProfile(
    id: string,
    payload: HospitalProfileUpdatePayload
  ): Promise<HospitalActionResponse> {
    const safePayload: HospitalProfileUpdatePayload = {
      name: payload.name.trim(),
      address: payload.address.trim(),
      phone: payload.phone.trim(),
      email: payload.email.trim(),
      timezone: payload.timezone.trim(),
    };

    const updated = await requestJson<Hospital>(ENDPOINTS.platformHospitalDetail(id), {
      method: 'PATCH',
      body: JSON.stringify(safePayload),
    });
    return {
      message: 'Hospital profile updated successfully.',
      hospital: updated,
    };
  },

  async activateHospital(id: string): Promise<HospitalActionResponse> {
    return requestJson<HospitalActionResponse>(ENDPOINTS.activateHospital(id), {
      method: 'POST',
    });
  },

  async suspendHospital(id: string): Promise<HospitalActionResponse> {
    return requestJson<HospitalActionResponse>(ENDPOINTS.suspendHospital(id), {
      method: 'POST',
    });
  },

  async assignInitialAdmin(
    id: string,
    payload: AssignInitialAdminPayload
  ): Promise<AssignInitialAdminResponse> {
    return requestJson<AssignInitialAdminResponse>(ENDPOINTS.assignHospitalAdmin(id), {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async getHospitalAdminProfile(
    hospitalId: string,
    options: RequestOptions = {}
  ): Promise<Hospital> {
    return requestJson<Hospital>(ENDPOINTS.hospitalProfile, {
      method: 'GET',
      headers: { 'X-Hospital-ID': hospitalId },
      signal: options.signal,
    });
  },

  async updateHospitalAdminProfile(
    hospitalId: string,
    payload: HospitalProfileUpdatePayload
  ): Promise<HospitalActionResponse> {
    const safePayload: HospitalProfileUpdatePayload = {
      name: payload.name.trim(),
      address: payload.address.trim(),
      phone: payload.phone.trim(),
      email: payload.email.trim(),
      timezone: payload.timezone.trim(),
    };
    return requestJson<HospitalActionResponse>(ENDPOINTS.hospitalProfile, {
      method: 'PATCH',
      headers: { 'X-Hospital-ID': hospitalId },
      body: JSON.stringify(safePayload),
    });
  },
};
