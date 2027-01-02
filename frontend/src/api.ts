import type {
  AuthUser,
  Invoice,
  InvoiceCreateInput,
  InvoiceListFilters,
  InvoiceStatus,
  InvoiceUpdateInput,
  PayablesSummary,
  RegisterInput,
  Vendor,
  VendorCreateInput,
} from './types'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

export class ApiError extends Error {
  status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

function extractErrorMessage(payload: unknown, fallback: string): string {
  if (payload && typeof payload === 'object' && 'detail' in payload) {
    const detail = (payload as { detail: unknown }).detail
    if (typeof detail === 'string') {
      return detail
    }
    if (Array.isArray(detail)) {
      return detail
        .map((item) => {
          if (item && typeof item === 'object') {
            const entry = item as { loc?: unknown; msg?: unknown }
            const location = Array.isArray(entry.loc)
              ? entry.loc.filter((part) => part !== 'body').join('.')
              : ''
            const message = typeof entry.msg === 'string' ? entry.msg : 'Invalid value'
            return location ? `${location}: ${message}` : message
          }
          return String(item)
        })
        .join('; ')
    }
  }
  return fallback
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response
  const headers = new Headers(options.headers)
  if (options.body !== undefined) {
    headers.set('Content-Type', 'application/json')
  }

  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...options,
      headers,
      credentials: 'include',
    })
  } catch {
    throw new ApiError('Unable to reach the PayablesFlow API. Check that the backend is running.', 0)
  }

  if (!response.ok) {
    let message = `Request failed with status ${response.status}`
    try {
      const payload: unknown = await response.json()
      message = extractErrorMessage(payload, message)
    } catch {
      message = `Request failed with status ${response.status}`
    }
    throw new ApiError(message, response.status)
  }

  if (response.status === 204) {
    return undefined as T
  }
  return (await response.json()) as T
}

export function getMe(): Promise<AuthUser> {
  return request<AuthUser>('/api/auth/me')
}

export function login(email: string, password: string): Promise<AuthUser> {
  return request<AuthUser>('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  })
}

export function register(input: RegisterInput): Promise<AuthUser> {
  return request<AuthUser>('/api/auth/register', {
    method: 'POST',
    body: JSON.stringify(input),
  })
}

export function logout(): Promise<{ message: string }> {
  return request<{ message: string }>('/api/auth/logout', {
    method: 'POST',
  })
}

export function listVendors(): Promise<Vendor[]> {
  return request<Vendor[]>('/api/vendors')
}

export function createVendor(input: VendorCreateInput): Promise<Vendor> {
  return request<Vendor>('/api/vendors', {
    method: 'POST',
    body: JSON.stringify(input),
  })
}

export function listInvoices(filters: InvoiceListFilters = {}): Promise<Invoice[]> {
  const params = new URLSearchParams()
  if (filters.vendor_id !== undefined) {
    params.set('vendor_id', String(filters.vendor_id))
  }
  if (filters.status !== undefined) {
    params.set('status', filters.status)
  }
  if (filters.overdue !== undefined) {
    params.set('overdue', String(filters.overdue))
  }
  const query = params.toString()
  return request<Invoice[]>(`/api/invoices${query ? `?${query}` : ''}`)
}

export function getInvoice(invoiceId: number): Promise<Invoice> {
  return request<Invoice>(`/api/invoices/${invoiceId}`)
}

export function createInvoice(input: InvoiceCreateInput): Promise<Invoice> {
  return request<Invoice>('/api/invoices', {
    method: 'POST',
    body: JSON.stringify(input),
  })
}

export function updateInvoice(invoiceId: number, input: InvoiceUpdateInput): Promise<Invoice> {
  return request<Invoice>(`/api/invoices/${invoiceId}`, {
    method: 'PATCH',
    body: JSON.stringify(input),
  })
}

export function updateInvoiceStatus(
  invoiceId: number,
  status: InvoiceStatus,
): Promise<Invoice> {
  return request<Invoice>(`/api/invoices/${invoiceId}/status`, {
    method: 'PATCH',
    body: JSON.stringify({ status }),
  })
}

export function getSummary(): Promise<PayablesSummary> {
  return request<PayablesSummary>('/api/summary')
}
