import { useState, type FormEvent } from 'react'
import { ApiError, createInvoice } from '../api'
import { addDaysISO, todayISO } from '../format'
import type { Invoice, Vendor } from '../types'
import { ErrorBanner } from './StateViews'

const AMOUNT_PATTERN = /^\d+(\.\d{1,2})?$/

interface InvoiceFormProps {
  vendors: Vendor[]
  onCreated: (invoice: Invoice) => void
  onCancel: () => void
}

export function InvoiceForm({ vendors, onCreated, onCancel }: InvoiceFormProps) {
  const today = todayISO()
  const [vendorId, setVendorId] = useState('')
  const [invoiceNumber, setInvoiceNumber] = useState('')
  const [amount, setAmount] = useState('')
  const [issueDate, setIssueDate] = useState(today)
  const [dueDate, setDueDate] = useState(addDaysISO(today, 30))
  const [description, setDescription] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (saving) {
      return
    }
    setError(null)

    if (!vendorId) {
      setError('Select a vendor.')
      return
    }
    if (!invoiceNumber.trim()) {
      setError('Invoice number is required.')
      return
    }
    if (!AMOUNT_PATTERN.test(amount.trim()) || Number(amount.trim()) <= 0) {
      setError('Amount must be a positive INR value with up to two decimal places, e.g. 25000.00.')
      return
    }
    if (!issueDate || !dueDate) {
      setError('Issue date and due date are required.')
      return
    }
    if (dueDate < issueDate) {
      setError('Due date cannot precede issue date.')
      return
    }

    setSaving(true)
    try {
      const invoice = await createInvoice({
        vendor_id: Number(vendorId),
        invoice_number: invoiceNumber.trim(),
        amount: amount.trim(),
        issue_date: issueDate,
        due_date: dueDate,
        description: description.trim() ? description.trim() : null,
      })
      onCreated(invoice)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not create the invoice.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <form className="form" onSubmit={handleSubmit} noValidate>
      {error && <ErrorBanner message={error} />}
      <div className="form-field">
        <label htmlFor="invoice-vendor">Vendor</label>
        <select
          id="invoice-vendor"
          value={vendorId}
          onChange={(event) => setVendorId(event.target.value)}
          disabled={saving}
          required
        >
          <option value="">Select a vendor</option>
          {vendors.map((vendor) => (
            <option key={vendor.id} value={vendor.id}>
              {vendor.name}
            </option>
          ))}
        </select>
      </div>

      <div className="form-grid">
        <div className="form-field">
          <label htmlFor="invoice-number">Invoice number</label>
          <input
            id="invoice-number"
            type="text"
            value={invoiceNumber}
            onChange={(event) => setInvoiceNumber(event.target.value)}
            placeholder="INV-2026-001"
            disabled={saving}
            required
          />
        </div>
        <div className="form-field">
          <label htmlFor="invoice-amount">Amount (INR)</label>
          <input
            id="invoice-amount"
            type="text"
            inputMode="decimal"
            value={amount}
            onChange={(event) => setAmount(event.target.value)}
            placeholder="25000.00"
            disabled={saving}
            required
          />
        </div>
      </div>

      <div className="form-grid">
        <div className="form-field">
          <label htmlFor="invoice-issue-date">Issue date</label>
          <input
            id="invoice-issue-date"
            type="date"
            value={issueDate}
            onChange={(event) => setIssueDate(event.target.value)}
            disabled={saving}
            required
          />
        </div>
        <div className="form-field">
          <label htmlFor="invoice-due-date">Due date</label>
          <input
            id="invoice-due-date"
            type="date"
            value={dueDate}
            onChange={(event) => setDueDate(event.target.value)}
            disabled={saving}
            required
          />
        </div>
      </div>

      <div className="form-field">
        <label htmlFor="invoice-description">Description (optional)</label>
        <textarea
          id="invoice-description"
          rows={3}
          value={description}
          onChange={(event) => setDescription(event.target.value)}
          placeholder="Goods or services covered by this invoice"
          disabled={saving}
        />
      </div>

      <div className="form-actions">
        <button type="button" className="btn btn-secondary" onClick={onCancel} disabled={saving}>
          Cancel
        </button>
        <button type="submit" className="btn btn-primary" disabled={saving || vendors.length === 0}>
          {saving ? 'Creating...' : 'Create invoice'}
        </button>
      </div>
      {vendors.length === 0 && (
        <p className="form-hint">Add a vendor before creating an invoice.</p>
      )}
    </form>
  )
}
