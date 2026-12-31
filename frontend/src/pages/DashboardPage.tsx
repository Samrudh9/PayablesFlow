import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, getSummary, listInvoices } from '../api'
import { StatusBadge } from '../components/StatusBadge'
import { EmptyState, ErrorBanner, LoadingState } from '../components/StateViews'
import { daysUntil, formatDate, formatINR, todayISO } from '../format'
import type { Invoice, PayablesSummary } from '../types'

export function DashboardPage() {
  const [summary, setSummary] = useState<PayablesSummary | null>(null)
  const [invoices, setInvoices] = useState<Invoice[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadToken, setReloadToken] = useState(0)

  useEffect(() => {
    let cancelled = false
    Promise.all([getSummary(), listInvoices()])
      .then(([summaryData, invoiceData]) => {
        if (cancelled) {
          return
        }
        setSummary(summaryData)
        setInvoices(invoiceData)
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.message : 'Could not load the dashboard.')
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false)
        }
      })
    return () => {
      cancelled = true
    }
  }, [reloadToken])

  const recentInvoices = [...invoices]
    .sort((a, b) => (a.created_at < b.created_at ? 1 : a.created_at > b.created_at ? -1 : b.id - a.id))
    .slice(0, 5)

  const today = todayISO()
  const upcoming = invoices
    .filter(
      (invoice) =>
        (invoice.status === 'pending_approval' || invoice.status === 'approved') &&
        invoice.due_date >= today,
    )
    .sort((a, b) => a.due_date.localeCompare(b.due_date))
    .slice(0, 6)

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="eyebrow">Overview</p>
          <h1>Dashboard</h1>
          <p className="page-subtitle">Payables across vendors, approvals, and due dates.</p>
        </div>
        <Link to="/invoices" className="btn btn-primary">
          View invoices
        </Link>
      </div>

      {loading && <LoadingState label="Loading dashboard..." />}
      {!loading && error && (
        <ErrorBanner
          message={error}
          onRetry={() => {
            setLoading(true)
            setError(null)
            setReloadToken((token) => token + 1)
          }}
        />
      )}

      {!loading && !error && summary && (
        <>
          <section className="stats-grid" aria-label="Financial summary">
            <article className="stat-card stat-card-primary">
              <p className="stat-label">Total payables</p>
              <p className="stat-value">{formatINR(summary.total_payable_amount)}</p>
              <p className="stat-meta">
                Pending approval + approved | {summary.total_invoices} invoice
                {summary.total_invoices === 1 ? '' : 's'} total
              </p>
            </article>
            <article className="stat-card">
              <p className="stat-label">Pending approval</p>
              <p className="stat-value">
                {formatINR(summary.amounts_by_status.pending_approval)}
              </p>
              <p className="stat-meta">
                {summary.counts_by_status.pending_approval} awaiting review
              </p>
            </article>
            <article className={`stat-card${summary.overdue_count > 0 ? ' stat-card-danger' : ''}`}>
              <p className="stat-label">Overdue</p>
              <p className="stat-value">{formatINR(summary.overdue_amount)}</p>
              <p className="stat-meta">
                {summary.overdue_count} overdue invoice{summary.overdue_count === 1 ? '' : 's'}
              </p>
            </article>
            <article className="stat-card">
              <p className="stat-label">Paid</p>
              <p className="stat-value">{formatINR(summary.paid_amount)}</p>
              <p className="stat-meta">{summary.counts_by_status.paid} marked paid</p>
            </article>
          </section>

          <section className="dashboard-grid">
            <article className="card">
              <div className="card-header">
                <div>
                  <h2>Recent invoices</h2>
                  <p className="card-subtitle">Latest records persisted in PayablesFlow</p>
                </div>
                <Link to="/invoices" className="text-link">
                  View all
                </Link>
              </div>
              {recentInvoices.length === 0 ? (
                <EmptyState
                  title="No invoices yet"
                  description="Create a vendor and invoice, or let Claude create them through MCP."
                />
              ) : (
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Invoice</th>
                        <th>Vendor</th>
                        <th className="numeric">Amount</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {recentInvoices.map((invoice) => (
                        <tr key={invoice.id}>
                          <td>
                            <Link className="table-link" to={`/invoices/${invoice.id}`}>
                              {invoice.invoice_number}
                            </Link>
                          </td>
                          <td>{invoice.vendor_name}</td>
                          <td className="numeric amount-cell">{formatINR(invoice.amount)}</td>
                          <td>
                            <StatusBadge status={invoice.status} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </article>

            <article className="card">
              <div className="card-header">
                <div>
                  <h2>Upcoming due dates</h2>
                  <p className="card-subtitle">Unpaid invoices due from today onward</p>
                </div>
              </div>
              {upcoming.length === 0 ? (
                <EmptyState
                  title="Nothing due soon"
                  description="Approved and pending invoices with future due dates will appear here."
                />
              ) : (
                <ul className="upcoming-list">
                  {upcoming.map((invoice) => {
                    const remaining = daysUntil(invoice.due_date, today)
                    return (
                      <li key={invoice.id} className="upcoming-item">
                        <div>
                          <Link className="table-link" to={`/invoices/${invoice.id}`}>
                            {invoice.invoice_number}
                          </Link>
                          <p className="upcoming-vendor">{invoice.vendor_name}</p>
                        </div>
                        <div className="upcoming-right">
                          <span className="amount-cell">{formatINR(invoice.amount)}</span>
                          <span className="upcoming-meta">
                            Due {formatDate(invoice.due_date)} ({remaining === 0 ? 'today' : `in ${remaining}d`})
                          </span>
                        </div>
                      </li>
                    )
                  })}
                </ul>
              )}
            </article>
          </section>
        </>
      )}
    </div>
  )
}
