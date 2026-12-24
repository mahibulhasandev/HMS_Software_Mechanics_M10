import { getActiveHospitalId, getCsrfToken } from './authService';

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? '';

export class ApiClientError extends Error {
  statusCode?: number;
  fieldErrors?: Record<string, string>;

  constructor(
    message: string,
    options?: { statusCode?: number; fieldErrors?: Record<string, string> }
  ) {
    super(message);
    this.name = 'ApiClientError';
    this.statusCode = options?.statusCode;
    this.fieldErrors = options?.fieldErrors;
  }
}

export async function apiFetch<T>(
  path: string,
  init?: RequestInit,
  options?: { requireHospital?: boolean; hospitalId?: string | null }
): Promise<T> {
  const requireHospital = options?.requireHospital ?? true;
  const resolvedHospitalId = (options?.hospitalId ?? getActiveHospitalId() ?? '').trim();

  if (requireHospital && !resolvedHospitalId) {
    throw new ApiClientError(
      'No active hospital selected. Please select an authorized hospital context.',
      { statusCode: 400 }
    );
  }

  const headers = new Headers(init?.headers);
  if (!headers.has('Content-Type') && init?.body) {
    headers.set('Content-Type', 'application/json');
  }
  if (requireHospital && resolvedHospitalId) {
    headers.set('X-Hospital-ID', resolvedHospitalId);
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
    response = await fetch(`${API_BASE}${path}`, {
      credentials: 'include',
      ...init,
      headers,
    });
  } catch (err) {
    if (err instanceof Error && err.name === 'AbortError') {
      throw err;
    }
    throw new ApiClientError('Unable to reach the server. Please check your connection.');
  }

  const payload = await response.json().catch(() => null);

  if (!response.ok) {
    const fieldErrors: Record<string, string> = {};
    let message = `Request failed (${response.status}).`;

    if (Array.isArray(payload) && payload.length > 0) {
      message = String(payload[0]);
    } else if (payload && typeof payload === 'object') {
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

    throw new ApiClientError(message, {
      statusCode: response.status,
      fieldErrors: Object.keys(fieldErrors).length ? fieldErrors : undefined,
    });
  }

  return payload as T;
}

export function unwrapList<T>(data: T[] | { results: T[] }): T[] {
  if (Array.isArray(data)) return data;
  if (data && Array.isArray(data.results)) return data.results;
  return [];
}
