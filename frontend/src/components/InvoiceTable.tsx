import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { formatDate, formatINR } from '../format'
import type { Invoice } from '../types'
import { OverdueBadge, StatusBadge } from './StatusBadge'
import { EmptyState } from './StateViews'

interface InvoiceTableProps {
  invoices: Invoice[]
  emptyTitle?: string
  emptyDescription?: string
  showVendor?: boolean
  footer?: ReactNode
}

export function InvoiceTable({
  invoices,
  emptyTitle = 'No invoices yet',
  emptyDescription = 'Create an invoice or ask Claude to create one through MCP.',
  showVendor = true,
  footer,
}: InvoiceTableProps) {
  if (invoices.length === 0) {
    return <EmptyState title={emptyTitle} description={emptyDescription} action={footer} />
  }

  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            <th>Invoice</th>
            {showVendor && <th>Vendor</th>}
            <th className="numeric">Amount</th>
            <th>Issued</th>
            <th>Due</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          {invoices.map((invoice) => (
            <tr key={invoice.id}>
              <td>
                <Link className="table-link" to={`/invoices/${invoice.id}`}>
                  {invoice.invoice_number}
                </Link>
              </td>
              {showVendor && (
                <td>
                  <Link className="table-link muted-link" to={`/vendors/${invoice.vendor_id}`}>
                    {invoice.vendor_name}
                  </Link>
                </td>
              )}
              <td className="numeric amount-cell">{formatINR(invoice.amount)}</td>
              <td>{formatDate(invoice.issue_date)}</td>
              <td>{formatDate(invoice.due_date)}</td>
              <td>
                <div className="badge-row">
                  <StatusBadge status={invoice.status} />
                  {invoice.is_overdue && <OverdueBadge />}
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
