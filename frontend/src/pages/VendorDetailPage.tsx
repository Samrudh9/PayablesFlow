import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ApiError, listInvoices, listVendors } from '../api'
import { InvoiceTable } from '../components/InvoiceTable'
import { ErrorBanner, LoadingState } from '../components/StateViews'
import { formatDate } from '../format'
import type { Invoice, Vendor } from '../types'

export function VendorDetailPage() {
  const { vendorId } = useParams()
  const numericId = Number(vendorId)
  const validId = Number.isInteger(numericId) && numericId > 0

  const [vendor, setVendor] = useState<Vendor | null>(null)
  const [invoices, setInvoices] = useState<Invoice[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadToken, setReloadToken] = useState(0)

  useEffect(() => {
    if (!validId) {
      return
    }
    let cancelled = false
    Promise.all([listVendors(), listInvoices({ vendor_id: numericId })])
      .then(([vendors, vendorInvoices]) => {
        if (cancelled) {
          return
        }
        const found = vendors.find((item) => item.id === numericId) ?? null
        if (!found) {
          setVendor(null)
          setError(`Vendor ${numericId} not found.`)
          return
        }
        setVendor(found)
        setInvoices(vendorInvoices)
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.message : 'Could not load the vendor.')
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
  }, [numericId, validId, reloadToken])

  if (!validId) {
    return (
      <div className="page">
        <Link to="/vendors" className="back-link">
          &larr; Back to vendors
        </Link>
        <ErrorBanner message="Invalid vendor id." />
      </div>
    )
  }

  if (loading) {
    return (
      <div className="page">
        <LoadingState label="Loading vendor..." />
      </div>
    )
  }

  if (error || !vendor) {
    return (
      <div className="page">
        <Link to="/vendors" className="back-link">
          &larr; Back to vendors
        </Link>
        <ErrorBanner
          message={error ?? 'Vendor not found.'}
          onRetry={() => {
            setLoading(true)
            setError(null)
            setReloadToken((token) => token + 1)
          }}
        />
      </div>
    )
  }

  return (
    <div className="page">
      <Link to="/vendors" className="back-link">
        &larr; Back to vendors
      </Link>

      <div className="page-header">
        <div>
          <p className="eyebrow">Vendor</p>
          <h1>{vendor.name}</h1>
          <p className="page-subtitle">Vendor details and associated invoices.</p>
        </div>
      </div>

      <section className="card">
        <div className="card-header">
          <h2>Vendor details</h2>
        </div>
        <dl className="detail-grid">
          <div className="detail-item">
            <dt>Vendor name</dt>
            <dd>{vendor.name}</dd>
          </div>
          <div className="detail-item">
            <dt>Email</dt>
            <dd>{vendor.email || 'Not provided'}</dd>
          </div>
          <div className="detail-item">
            <dt>Phone</dt>
            <dd>{vendor.phone || 'Not provided'}</dd>
          </div>
          <div className="detail-item">
            <dt>Added</dt>
            <dd>{formatDate(vendor.created_at.slice(0, 10))}</dd>
          </div>
        </dl>
      </section>

      <section className="card">
        <div className="card-header">
          <div>
            <h2>Associated invoices</h2>
            <p className="card-subtitle">
              {invoices.length} invoice{invoices.length === 1 ? '' : 's'} for this vendor
            </p>
          </div>
          <Link to="/invoices" className="text-link">
            All invoices
          </Link>
        </div>
        <InvoiceTable
          invoices={invoices}
          showVendor={false}
          emptyTitle="No invoices for this vendor"
          emptyDescription="Create an invoice from the Invoices page or through Claude MCP."
          footer={
            <Link to="/invoices" className="btn btn-primary">
              Go to invoices
            </Link>
          }
        />
      </section>
    </div>
  )
}
