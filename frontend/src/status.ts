import type { InvoiceStatus } from './types'

const STATUS_LABELS: Record<InvoiceStatus, string> = {
  draft: 'Draft',
  pending_approval: 'Pending approval',
  approved: 'Approved',
  rejected: 'Rejected',
  paid: 'Paid',
}

export function statusLabel(status: InvoiceStatus): string {
  return STATUS_LABELS[status] ?? status
}
