export interface AuthUser {
  email: string
}

export interface RegisterInput {
  full_name: string
  email: string
  business_name: string
  password: string
}

export type InvoiceStatus =
  | 'draft'
  | 'pending_approval'
  | 'approved'
  | 'rejected'
  | 'paid'

export interface Vendor {
  id: number
  name: string
  email: string | null
  phone: string | null
  created_at: string
  updated_at: string
}

export interface Invoice {
  id: number
  vendor_id: number
  vendor_name: string
  invoice_number: string
  amount: string
  currency: string
  issue_date: string
  due_date: string
  description: string | null
  status: InvoiceStatus
  is_overdue: boolean
  created_at: string
  updated_at: string
}

export interface PayablesSummary {
  currency: string
  as_of: string
  total_vendors: number
  total_invoices: number
  counts_by_status: Record<InvoiceStatus, number>
  total_payable_amount: string
  overdue_amount: string
  overdue_count: number
  paid_amount: string
  amounts_by_status: Record<InvoiceStatus, string>
}

export interface VendorCreateInput {
  name: string
  email?: string
  phone?: string
}

export interface InvoiceCreateInput {
  vendor_id: number
  invoice_number: string
  amount: string
  issue_date: string
  due_date: string
  description?: string | null
}

export interface InvoiceUpdateInput {
  invoice_number?: string
  amount?: string
  issue_date?: string
  due_date?: string
  description?: string | null
}

export interface InvoiceListFilters {
  vendor_id?: number
  status?: InvoiceStatus
  overdue?: boolean
}
