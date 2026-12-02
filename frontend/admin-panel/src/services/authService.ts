import { LoginResponse, MeResponse } from '../types/auth';

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? '';

const AUTH_ENDPOINTS = {
  csrf: `${API_BASE}/api/auth/csrf/`,
  login: `${API_BASE}/api/auth/login/`,
  logout: `${API_BASE}/api/auth/logout/`,
  me: `${API_BASE}/api/auth/me/`,
} as const;

export class AuthServiceError extends Error {
  statusCode?: number;
  isNetworkError: boolean;
  isAuthError: boolean;

  constructor(
    message: string,
    options?: {
      statusCode?: number;
      isNetworkError?: boolean;
    }
  ) {
    super(message);
    this.name = 'AuthServiceError';
    this.statusCode = options?.statusCode;
    this.isNetworkError = Boolean(options?.isNetworkError);
    this.isAuthError = options?.statusCode === 401 || options?.statusCode === 403;
  }
}

export const ACTIVE_HOSPITAL_STORAGE_KEY = 'hms_active_hospital_id';

export function getActiveHospitalId(): string | null {
  if (typeof window === 'undefined') return null;
  return window.localStorage.getItem(ACTIVE_HOSPITAL_STORAGE_KEY);
}

export function getCsrfToken(): string | null {
  if (typeof document === 'undefined') return null;
  const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : null;
}

function extractErrorMessage(payload: unknown, fallback: string): string {
  if (!payload || typeof payload !== 'object') return fallback;
  const record = payload as Record<string, unknown>;
  if (typeof record.detail === 'string') return record.detail;
  if (typeof record.message === 'string') return record.message;
  if (Array.isArray(record.non_field_errors) && typeof record.non_field_errors[0] === 'string') {
    return record.non_field_errors[0];
  }
  for (const val of Object.values(record)) {
    if (Array.isArray(val) && typeof val[0] === 'string') return val[0];
    if (typeof val === 'string') return val;
  }
  return fallback;
}

async function authFetch<T>(url: string, init?: RequestInit): Promise<T> {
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

  let response: Response;
  try {
    response = await fetch(url, {
      credentials: 'include',
      ...init,
      headers,
    });
  } catch {
    throw new AuthServiceError('Unable to reach the server. Please check your connection.', {
      isNetworkError: true,
    });
  }

  const payload = await response.json().catch(() => null);

  if (!response.ok) {
    throw new AuthServiceError(
      extractErrorMessage(payload, `Authentication request failed (${response.status}).`),
      { statusCode: response.status }
    );
  }

  return payload as T;
}

export const authService = {
  async ensureCsrf(): Promise<void> {
    await authFetch<{ detail: string }>(AUTH_ENDPOINTS.csrf, { method: 'GET' });
  },

  async login(identifier: string, password: string): Promise<LoginResponse> {
    if (!getCsrfToken()) {
      await this.ensureCsrf();
    }
    return authFetch<LoginResponse>(AUTH_ENDPOINTS.login, {
      method: 'POST',
      body: JSON.stringify({ identifier, password }),
    });
  },

  async logout(): Promise<void> {
    if (!getCsrfToken()) {
      await this.ensureCsrf().catch(() => undefined);
    }
    await authFetch<{ message: string }>(AUTH_ENDPOINTS.logout, {
      method: 'POST',
    });
  },

  async getMe(): Promise<MeResponse | null> {
    try {
      return await authFetch<MeResponse>(AUTH_ENDPOINTS.me, { method: 'GET' });
    } catch (err) {
      if (err instanceof AuthServiceError && (err.statusCode === 401 || err.statusCode === 403)) {
        return null;
      }
      throw err;
    }
  },
};
