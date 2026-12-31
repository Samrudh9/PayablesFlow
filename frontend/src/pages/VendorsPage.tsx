import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, createVendor, listInvoices, listVendors } from '../api'
import { Modal } from '../components/Modal'
import { EmptyState, ErrorBanner, LoadingState } from '../components/StateViews'
import { formatDate } from '../format'
import type { Invoice, Vendor } from '../types'

interface VendorFormProps {
  onCreated: (vendor: Vendor) => void
  onCancel: () => void
}

function VendorForm({ onCreated, onCancel }: VendorFormProps) {
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [phone, setPhone] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (saving) {
      return
    }
    setError(null)
    if (!name.trim()) {
      setError('Vendor name is required.')
      return
    }

    setSaving(true)
    try {
      const vendor = await createVendor({
        name: name.trim(),
        email: email.trim() ? email.trim() : undefined,
        phone: phone.trim() ? phone.trim() : undefined,
      })
      onCreated(vendor)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not create the vendor.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <form className="form" onSubmit={handleSubmit} noValidate>
      {error && <ErrorBanner message={error} />}
      <div className="form-field">
        <label htmlFor="vendor-name">Vendor name</label>
        <input
          id="vendor-name"
          type="text"
          value={name}
          onChange={(event) => setName(event.target.value)}
          placeholder="Acme Supplies Pvt Ltd"
          disabled={saving}
          required
        />
      </div>
      <div className="form-grid">
        <div className="form-field">
          <label htmlFor="vendor-email">Email (optional)</label>
          <input
            id="vendor-email"
            type="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            placeholder="billing@vendor.com"
            disabled={saving}
          />
        </div>
        <div className="form-field">
          <label htmlFor="vendor-phone">Phone (optional)</label>
          <input
            id="vendor-phone"
            type="text"
            value={phone}
            onChange={(event) => setPhone(event.target.value)}
            placeholder="+91 98765 43210"
            disabled={saving}
          />
        </div>
      </div>
      <div className="form-actions">
        <button type="button" className="btn btn-secondary" onClick={onCancel} disabled={saving}>
          Cancel
        </button>
        <button type="submit" className="btn btn-primary" disabled={saving}>
          {saving ? 'Creating...' : 'Create vendor'}
        </button>
      </div>
    </form>
  )
}

export function VendorsPage() {
  const [vendors, setVendors] = useState<Vendor[]>([])
  const [invoices, setInvoices] = useState<Invoice[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [createOpen, setCreateOpen] = useState(false)
  const [reloadToken, setReloadToken] = useState(0)

  useEffect(() => {
    let cancelled = false
    Promise.all([listVendors(), listInvoices()])
      .then(([vendorData, invoiceData]) => {
        if (cancelled) {
          return
        }
        setVendors(vendorData)
        setInvoices(invoiceData)
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.message : 'Could not load vendors.')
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

  const invoiceCounts = new Map<number, number>()
  for (const invoice of invoices) {
    invoiceCounts.set(invoice.vendor_id, (invoiceCounts.get(invoice.vendor_id) ?? 0) + 1)
  }

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="eyebrow">Directory</p>
          <h1>Vendors</h1>
          <p className="page-subtitle">Suppliers you owe and their associated invoices.</p>
        </div>
        <button type="button" className="btn btn-primary" onClick={() => setCreateOpen(true)}>
          New vendor
        </button>
      </div>

      {notice && (
        <div className="alert alert-success" role="status">
          {notice}
        </div>
      )}

      <section className="card">
        {loading && <LoadingState label="Loading vendors..." />}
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
        {!loading && !error && vendors.length === 0 && (
          <EmptyState
            title="No vendors yet"
            description="Add your first vendor to start tracking invoices."
            action={
              <button type="button" className="btn btn-primary" onClick={() => setCreateOpen(true)}>
                New vendor
              </button>
            }
          />
        )}
        {!loading && !error && vendors.length > 0 && (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Vendor</th>
                  <th>Email</th>
                  <th>Phone</th>
                  <th className="numeric">Invoices</th>
                  <th>Added</th>
                </tr>
              </thead>
              <tbody>
                {vendors.map((vendor) => (
                  <tr key={vendor.id}>
                    <td>
                      <Link className="table-link" to={`/vendors/${vendor.id}`}>
                        {vendor.name}
                      </Link>
                    </td>
                    <td>{vendor.email || <span className="muted-text">-</span>}</td>
                    <td>{vendor.phone || <span className="muted-text">-</span>}</td>
                    <td className="numeric">{invoiceCounts.get(vendor.id) ?? 0}</td>
                    <td>{formatDate(vendor.created_at.slice(0, 10))}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {createOpen && (
        <Modal title="New vendor" onClose={() => setCreateOpen(false)}>
          <VendorForm
            onCancel={() => setCreateOpen(false)}
            onCreated={(vendor) => {
              setCreateOpen(false)
              setNotice(`Vendor ${vendor.name} created.`)
              setLoading(true)
              setError(null)
              setReloadToken((token) => token + 1)
            }}
          />
        </Modal>
      )}
    </div>
  )
}
