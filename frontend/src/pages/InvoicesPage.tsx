import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ApiError, listInvoices, listVendors } from '../api'
import { InvoiceForm } from '../components/InvoiceForm'
import { InvoiceTable } from '../components/InvoiceTable'
import { Modal } from '../components/Modal'
import { ErrorBanner, LoadingState } from '../components/StateViews'
import type { Invoice, InvoiceStatus, Vendor } from '../types'

const STATUS_OPTIONS: { value: InvoiceStatus; label: string }[] = [
  { value: 'draft', label: 'Draft' },
  { value: 'pending_approval', label: 'Pending approval' },
  { value: 'approved', label: 'Approved' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'paid', label: 'Paid' },
]

export function InvoicesPage() {
  const navigate = useNavigate()
  const [invoices, setInvoices] = useState<Invoice[]>([])
  const [vendors, setVendors] = useState<Vendor[]>([])
  const [vendorsError, setVendorsError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [statusFilter, setStatusFilter] = useState<InvoiceStatus | ''>('')
  const [overdueOnly, setOverdueOnly] = useState(false)
  const [search, setSearch] = useState('')
  const [createOpen, setCreateOpen] = useState(false)
  const [reloadToken, setReloadToken] = useState(0)

  useEffect(() => {
    let cancelled = false
    listInvoices({
      status: statusFilter || undefined,
      overdue: overdueOnly ? true : undefined,
    })
      .then((data) => {
        if (!cancelled) {
          setInvoices(data)
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.message : 'Could not load invoices.')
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
  }, [statusFilter, overdueOnly, reloadToken])

  useEffect(() => {
    let cancelled = false
    listVendors()
      .then((data) => {
        if (!cancelled) {
          setVendors(data)
          setVendorsError(null)
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setVendorsError(err instanceof ApiError ? err.message : 'Could not load vendors.')
        }
      })
    return () => {
      cancelled = true
    }
  }, [])

  const query = search.trim().toLowerCase()
  const filteredInvoices = query
    ? invoices.filter(
        (invoice) =>
          invoice.invoice_number.toLowerCase().includes(query) ||
          invoice.vendor_name.toLowerCase().includes(query),
      )
    : invoices

  const hasFilters = statusFilter !== '' || overdueOnly || search.trim() !== ''

  function clearFilters() {
    if (statusFilter !== '' || overdueOnly) {
      setLoading(true)
      setError(null)
    }
    setStatusFilter('')
    setOverdueOnly(false)
    setSearch('')
  }

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="eyebrow">Payables</p>
          <h1>Invoices</h1>
          <p className="page-subtitle">Track invoices, approvals, and due dates.</p>
        </div>
        <button type="button" className="btn btn-primary" onClick={() => setCreateOpen(true)}>
          New invoice
        </button>
      </div>

      <section className="card">
        <div className="toolbar">
          <div className="form-field toolbar-search">
            <label htmlFor="invoice-search" className="sr-only">
              Search invoices
            </label>
            <input
              id="invoice-search"
              type="search"
              placeholder="Search by invoice number or vendor"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </div>
          <div className="form-field toolbar-field">
            <label htmlFor="status-filter">Status</label>
            <select
              id="status-filter"
              value={statusFilter}
              onChange={(event) => {
                setLoading(true)
                setError(null)
                setStatusFilter(event.target.value as InvoiceStatus | '')
              }}
            >
              <option value="">All statuses</option>
              {STATUS_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>
          <label className="checkbox-field">
            <input
              type="checkbox"
              checked={overdueOnly}
              onChange={(event) => {
                setLoading(true)
                setError(null)
                setOverdueOnly(event.target.checked)
              }}
            />
            <span>Overdue only</span>
          </label>
          {hasFilters && (
            <button type="button" className="btn btn-secondary btn-small" onClick={clearFilters}>
              Clear filters
            </button>
          )}
        </div>

        {loading && <LoadingState label="Loading invoices..." />}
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
        {!loading && !error && (
          <InvoiceTable
            invoices={filteredInvoices}
            emptyTitle={hasFilters ? 'No matching invoices' : 'No invoices yet'}
            emptyDescription={
              hasFilters
                ? 'Try adjusting your search or filters.'
                : 'Create an invoice or ask Claude to create one through MCP.'
            }
            footer={
              hasFilters ? (
                <button type="button" className="btn btn-secondary" onClick={clearFilters}>
                  Clear filters
                </button>
              ) : (
                <button type="button" className="btn btn-primary" onClick={() => setCreateOpen(true)}>
                  New invoice
                </button>
              )
            }
          />
        )}
      </section>

      {createOpen && (
        <Modal title="New invoice" onClose={() => setCreateOpen(false)} wide>
          {vendorsError && <ErrorBanner message={vendorsError} />}
          <InvoiceForm
            vendors={vendors}
            onCancel={() => setCreateOpen(false)}
            onCreated={(invoice) => {
              setCreateOpen(false)
              navigate(`/invoices/${invoice.id}`, {
                state: { notice: `Invoice ${invoice.invoice_number} created as a draft.` },
              })
            }}
          />
        </Modal>
      )}
    </div>
  )
}
