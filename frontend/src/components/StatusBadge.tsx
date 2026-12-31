import { statusLabel } from '../status'
import type { InvoiceStatus } from '../types'

export function StatusBadge({ status }: { status: InvoiceStatus }) {
  return (
    <span className={`badge badge-${status}`} data-testid={`status-${status}`}>
      {statusLabel(status)}
    </span>
  )
}

export function OverdueBadge() {
  return <span className="badge badge-overdue">Overdue</span>
}
