import {
  Hospital,
  HospitalActionResponse,
  HospitalCreatePayload,
  HospitalListParams,
  HospitalProfileUpdatePayload,
  PaginatedResponse,
  ServiceValidationError,
} from '../types';
import { MOCK_HOSPITALS } from './hospitalMockData';

/**
 * Service configuration:
 * Phase 1 UI runs against the separated in-memory mock adapter by default so all
 * flows work cleanly without requiring an authenticated Django session yet.
 * Setting VITE_USE_MOCK_HOSPITALS=false switches all calls to the real DRF endpoints
 * defined in apps/hospitals/urls.py.
 */
const USE_MOCK_API = import.meta.env.VITE_USE_MOCK_HOSPITALS !== 'false';
const API_BASE = import.meta.env.VITE_API_BASE_URL ?? '';

const ENDPOINTS = {
  platformHospitals: `${API_BASE}/api/platform/hospitals/`,
  platformHospitalDetail: (id: string) => `${API_BASE}/api/platform/hospitals/${id}/`,
  activateHospital: (id: string) => `${API_BASE}/api/platform/hospitals/${id}/activate/`,
  suspendHospital: (id: string) => `${API_BASE}/api/platform/hospitals/${id}/suspend/`,
  hospitalProfile: `${API_BASE}/api/admin/hospital-profile/`,
} as const;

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

function getCsrfToken(): string | null {
  if (typeof document === 'undefined') return null;
  const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : null;
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (!headers.has('Content-Type') && init?.body) {
    headers.set('Content-Type', 'application/json');
  }
  const method = (init?.method || 'GET').toUpperCase();
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    const csrf = getCsrfToken();
    if (csrf) {
      headers.set('X-CSRFToken', csrf);
    }
  }

  const response = await fetch(url, {
    credentials: 'include',
    ...init,
    headers,
  });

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

let mockStore: Hospital[] = MOCK_HOSPITALS.map((h) => ({ ...h }));

function delay(ms = 180, signal?: AbortSignal): Promise<void> {
  if (signal?.aborted) {
    return Promise.reject(new DOMException('The operation was aborted.', 'AbortError'));
  }
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      clearTimeout(timer);
      reject(new DOMException('The operation was aborted.', 'AbortError'));
    };
    signal?.addEventListener('abort', onAbort, { once: true });
  });
}

function generateUuid(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    const v = c === 'x' ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
}

function paginateItems<T>(items: T[], page = 1, pageSize = 5): PaginatedResponse<T> {
  const safePageSize = Math.max(1, pageSize);
  const totalPages = Math.max(1, Math.ceil(items.length / safePageSize));
  const safePage = Math.min(Math.max(1, page), totalPages);
  const start = (safePage - 1) * safePageSize;
  const results = items.slice(start, start + safePageSize);

  return {
    count: items.length,
    next: safePage < totalPages ? `?page=${safePage + 1}` : null,
    previous: safePage > 1 ? `?page=${safePage - 1}` : null,
    results,
    page: safePage,
    page_size: safePageSize,
    total_pages: totalPages,
  };
}

export interface RequestOptions {
  signal?: AbortSignal;
}

export const hospitalService = {
  isMockMode: USE_MOCK_API,

  async listHospitals(
    params: HospitalListParams = {},
    options: RequestOptions = {}
  ): Promise<PaginatedResponse<Hospital>> {
    const page = params.page ?? 1;
    const requestedPageSize = params.page_size ?? 5;

    if (!USE_MOCK_API) {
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

      // Backend currently has no DEFAULT_PAGINATION_CLASS and returns a flat array.
      if (Array.isArray(data)) {
        return paginateItems(data, page, requestedPageSize);
      }

      // Defensive handling if server-side DRF pagination is enabled later without assuming PAGE_SIZE=5.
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
    }

    await delay(180, options.signal);
    let filtered = [...mockStore];

    if (params.status) {
      filtered = filtered.filter((h) => h.status === params.status);
    }

    if (params.timezone) {
      filtered = filtered.filter((h) => h.timezone === params.timezone);
    }

    if (params.search?.trim()) {
      const q = params.search.trim().toLowerCase();
      filtered = filtered.filter(
        (h) =>
          h.name.toLowerCase().includes(q) ||
          (h.registration_number ?? '').toLowerCase().includes(q) ||
          h.email.toLowerCase().includes(q) ||
          h.phone.toLowerCase().includes(q)
      );
    }

    const ordering = params.ordering ?? 'name';
    const desc = ordering.startsWith('-');
    const field = (desc ? ordering.slice(1) : ordering) as keyof Hospital;

    filtered.sort((a, b) => {
      const valA = String(a[field] ?? '').toLowerCase();
      const valB = String(b[field] ?? '').toLowerCase();
      if (valA < valB) return desc ? 1 : -1;
      if (valA > valB) return desc ? -1 : 1;
      return 0;
    });

    return paginateItems(filtered, page, requestedPageSize);
  },

  async getHospital(id: string, options: RequestOptions = {}): Promise<Hospital> {
    if (!USE_MOCK_API) {
      return requestJson<Hospital>(ENDPOINTS.platformHospitalDetail(id), {
        signal: options.signal,
      });
    }

    await delay(180, options.signal);
    const found = mockStore.find((h) => h.id === id);
    if (!found) {
      throw new HospitalServiceError('Hospital not found.', { statusCode: 404 });
    }
    return { ...found };
  },

  async createHospital(payload: HospitalCreatePayload): Promise<Hospital> {
    if (!USE_MOCK_API) {
      return requestJson<Hospital>(ENDPOINTS.platformHospitals, {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    }

    await delay(250);
    const trimmedReg = payload.registration_number?.trim() || null;
    if (trimmedReg) {
      const duplicate = mockStore.some(
        (h) => (h.registration_number ?? '').toLowerCase() === trimmedReg.toLowerCase()
      );
      if (duplicate) {
        throw new HospitalServiceError(
          'A hospital with this registration number already exists.',
          {
            fieldErrors: {
              registration_number: 'A hospital with this registration number already exists.',
            },
            statusCode: 400,
          }
        );
      }
    }

    const now = new Date().toISOString();
    const newHospital: Hospital = {
      id: generateUuid(),
      registration_number: trimmedReg,
      name: payload.name.trim(),
      address: payload.address.trim(),
      phone: payload.phone.trim(),
      email: payload.email.trim(),
      status: payload.status ?? 'active',
      timezone: payload.timezone?.trim() || 'Asia/Dhaka',
      created_at: now,
      updated_at: now,
    };

    mockStore = [newHospital, ...mockStore];
    return { ...newHospital };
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

    if (!USE_MOCK_API) {
      const updated = await requestJson<Hospital>(ENDPOINTS.platformHospitalDetail(id), {
        method: 'PATCH',
        body: JSON.stringify(safePayload),
      });
      return {
        message: 'Hospital profile updated successfully.',
        hospital: updated,
      };
    }

    await delay(220);
    const index = mockStore.findIndex((h) => h.id === id);
    if (index === -1) {
      throw new HospitalServiceError('Hospital not found.', { statusCode: 404 });
    }

    const existing = mockStore[index];
    const updated: Hospital = {
      ...existing,
      ...safePayload,
      id: existing.id,
      registration_number: existing.registration_number,
      status: existing.status,
      created_at: existing.created_at,
      updated_at: new Date().toISOString(),
    };

    mockStore[index] = updated;
    return {
      message: 'Hospital profile updated successfully.',
      hospital: { ...updated },
    };
  },

  async activateHospital(id: string): Promise<HospitalActionResponse> {
    if (!USE_MOCK_API) {
      return requestJson<HospitalActionResponse>(ENDPOINTS.activateHospital(id), {
        method: 'POST',
      });
    }

    await delay(220);
    const index = mockStore.findIndex((h) => h.id === id);
    if (index === -1) {
      throw new HospitalServiceError('Hospital not found.', { statusCode: 404 });
    }

    const existing = mockStore[index];
    if (existing.status === 'active') {
      throw new HospitalServiceError('Hospital is already active.', { statusCode: 400 });
    }

    const updated: Hospital = {
      ...existing,
      status: 'active',
      updated_at: new Date().toISOString(),
    };
    mockStore[index] = updated;

    return {
      message: `Hospital '${updated.name}' has been activated successfully.`,
      hospital: { ...updated },
    };
  },

  async suspendHospital(id: string): Promise<HospitalActionResponse> {
    if (!USE_MOCK_API) {
      return requestJson<HospitalActionResponse>(ENDPOINTS.suspendHospital(id), {
        method: 'POST',
      });
    }

    await delay(220);
    const index = mockStore.findIndex((h) => h.id === id);
    if (index === -1) {
      throw new HospitalServiceError('Hospital not found.', { statusCode: 404 });
    }

    const existing = mockStore[index];
    if (existing.status === 'suspended') {
      throw new HospitalServiceError('Hospital is already suspended.', { statusCode: 400 });
    }

    const updated: Hospital = {
      ...existing,
      status: 'suspended',
      updated_at: new Date().toISOString(),
    };
    mockStore[index] = updated;

    return {
      message: `Hospital '${updated.name}' has been suspended.`,
      hospital: { ...updated },
    };
  },

  resetMockData() {
    mockStore = MOCK_HOSPITALS.map((h) => ({ ...h }));
  },
};
