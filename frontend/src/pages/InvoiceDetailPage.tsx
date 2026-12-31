import { useEffect, useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { ApiError, getInvoice, updateInvoice, updateInvoiceStatus } from '../api'
import { OverdueBadge, StatusBadge } from '../components/StatusBadge'
import { statusLabel } from '../status'
import { ErrorBanner, LoadingState, SuccessBanner } from '../components/StateViews'
import { formatDate, formatDateTime, formatINR } from '../format'
import type { Invoice, InvoiceStatus } from '../types'

const AMOUNT_PATTERN = /^\d+(\.\d{1,2})?$/

interface LocationState {
  notice?: string
}

export function InvoiceDetailPage() {
  const { invoiceId } = useParams()
  const navigate = useNavigate()
  const location = useLocation()
  const initialNotice = (location.state as LocationState | null)?.notice ?? null

  const [invoice, setInvoice] = useState<Invoice | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(initialNotice)
  const [actionError, setActionError] = useState<string | null>(null)
  const [actionPending, setActionPending] = useState(false)
  const [confirmReject, setConfirmReject] = useState(false)

  const [editing, setEditing] = useState(false)
  const [editNumber, setEditNumber] = useState('')
  const [editAmount, setEditAmount] = useState('')
  const [editIssueDate, setEditIssueDate] = useState('')
  const [editDueDate, setEditDueDate] = useState('')
  const [editDescription, setEditDescription] = useState('')
  const [editError, setEditError] = useState<string | null>(null)
  const [savingEdit, setSavingEdit] = useState(false)

  const numericId = Number(invoiceId)
  const validId = Number.isInteger(numericId) && numericId > 0
  const [reloadToken, setReloadToken] = useState(0)

  useEffect(() => {
    if (!validId) {
      return
    }
    let cancelled = false
    getInvoice(numericId)
      .then((data) => {
        if (!cancelled) {
          setInvoice(data)
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.message : 'Could not load the invoice.')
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

  useEffect(() => {
    if (initialNotice) {
      navigate(location.pathname, { replace: true, state: null })
    }
  }, [initialNotice, location.pathname, navigate])

  function startEditing() {
    if (!invoice) {
      return
    }
    setEditNumber(invoice.invoice_number)
    setEditAmount(invoice.amount)
    setEditIssueDate(invoice.issue_date)
    setEditDueDate(invoice.due_date)
    setEditDescription(invoice.description ?? '')
    setEditError(null)
    setEditing(true)
  }

  async function handleEditSubmit(event: FormEvent) {
    event.preventDefault()
    if (!invoice || savingEdit) {
      return
    }
    setEditError(null)

    if (!editNumber.trim()) {
      setEditError('Invoice number is required.')
      return
    }
    if (!AMOUNT_PATTERN.test(editAmount.trim()) || Number(editAmount.trim()) <= 0) {
      setEditError('Amount must be a positive INR value with up to two decimal places.')
      return
    }
    if (!editIssueDate || !editDueDate) {
      setEditError('Issue date and due date are required.')
      return
    }
    if (editDueDate < editIssueDate) {
      setEditError('Due date cannot precede issue date.')
      return
    }

    setSavingEdit(true)
    try {
      const updated = await updateInvoice(invoice.id, {
        invoice_number: editNumber.trim(),
        amount: editAmount.trim(),
        issue_date: editIssueDate,
        due_date: editDueDate,
        description: editDescription.trim() ? editDescription.trim() : null,
      })
      setInvoice(updated)
      setEditing(false)
      setNotice('Invoice updated.')
    } catch (err) {
      setEditError(err instanceof ApiError ? err.message : 'Could not update the invoice.')
    } finally {
      setSavingEdit(false)
    }
  }

  async function transition(target: InvoiceStatus) {
    if (!invoice || actionPending) {
      return
    }
    setActionPending(true)
    setActionError(null)
    setConfirmReject(false)
    try {
      const updated = await updateInvoiceStatus(invoice.id, target)
      setInvoice(updated)
      const messages: Record<InvoiceStatus, string> = {
        draft: 'Invoice moved back to draft.',
        pending_approval: 'Invoice submitted for approval.',
        approved: 'Invoice approved.',
        rejected: 'Invoice rejected. This status is final.',
        paid: 'Invoice marked as paid. This is a bookkeeping status only; no payment was executed.',
      }
      setNotice(messages[target])
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Could not update the invoice status.')
    } finally {
      setActionPending(false)
    }
  }

  if (!validId) {
    return (
      <div className="page">
        <Link to="/invoices" className="back-link">
          &larr; Back to invoices
        </Link>
        <ErrorBanner message="Invalid invoice id." />
      </div>
    )
  }

  if (loading) {
    return (
      <div className="page">
        <LoadingState label="Loading invoice..." />
      </div>
    )
  }

  if (error || !invoice) {
    return (
      <div className="page">
        <Link to="/invoices" className="back-link">
          &larr; Back to invoices
        </Link>
        <ErrorBanner
          message={error ?? 'Invoice not found.'}
          onRetry={() => {
            setLoading(true)
            setError(null)
            setReloadToken((token) => token + 1)
          }}
        />
      </div>
    )
  }

  const isDraft = invoice.status === 'draft'

  return (
    <div className="page">
      <Link to="/invoices" className="back-link">
        &larr; Back to invoices
      </Link>

      <div className="page-header">
        <div>
          <p className="eyebrow">Invoice</p>
          <h1>{invoice.invoice_number}</h1>
          <div className="badge-row header-badges">
            <StatusBadge status={invoice.status} />
            {invoice.is_overdue && <OverdueBadge />}
            <span className="header-amount">{formatINR(invoice.amount)}</span>
          </div>
        </div>
        {isDraft && !editing && (
          <button type="button" className="btn btn-secondary" onClick={startEditing}>
            Edit invoice
          </button>
        )}
      </div>

      {notice && <SuccessBanner message={notice} />}
      {actionError && <ErrorBanner message={actionError} />}

      <div className="detail-layout">
        <section className="card">
          <div className="card-header">
            <h2>Invoice details</h2>
          </div>

          {editing ? (
            <form className="form" onSubmit={handleEditSubmit} noValidate>
              {editError && <ErrorBanner message={editError} />}
              <div className="form-grid">
                <div className="form-field">
                  <label htmlFor="edit-invoice-number">Invoice number</label>
                  <input
                    id="edit-invoice-number"
                    type="text"
                    value={editNumber}
                    onChange={(event) => setEditNumber(event.target.value)}
                    disabled={savingEdit}
                    required
                  />
                </div>
                <div className="form-field">
                  <label htmlFor="edit-amount">Amount (INR)</label>
                  <input
                    id="edit-amount"
                    type="text"
                    inputMode="decimal"
                    value={editAmount}
                    onChange={(event) => setEditAmount(event.target.value)}
                    disabled={savingEdit}
                    required
                  />
                </div>
              </div>
              <div className="form-grid">
                <div className="form-field">
                  <label htmlFor="edit-issue-date">Issue date</label>
                  <input
                    id="edit-issue-date"
                    type="date"
                    value={editIssueDate}
                    onChange={(event) => setEditIssueDate(event.target.value)}
                    disabled={savingEdit}
                    required
                  />
                </div>
                <div className="form-field">
                  <label htmlFor="edit-due-date">Due date</label>
                  <input
                    id="edit-due-date"
                    type="date"
                    value={editDueDate}
                    onChange={(event) => setEditDueDate(event.target.value)}
                    disabled={savingEdit}
                    required
                  />
                </div>
              </div>
              <div className="form-field">
                <label htmlFor="edit-description">Description</label>
                <textarea
                  id="edit-description"
                  rows={3}
                  value={editDescription}
                  onChange={(event) => setEditDescription(event.target.value)}
                  disabled={savingEdit}
                />
              </div>
              <div className="form-actions">
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => setEditing(false)}
                  disabled={savingEdit}
                >
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary" disabled={savingEdit}>
                  {savingEdit ? 'Saving...' : 'Save changes'}
                </button>
              </div>
            </form>
          ) : (
            <dl className="detail-grid">
              <div className="detail-item">
                <dt>Vendor</dt>
                <dd>
                  <Link className="text-link" to={`/vendors/${invoice.vendor_id}`}>
                    {invoice.vendor_name}
                  </Link>
                </dd>
              </div>
              <div className="detail-item">
                <dt>Invoice number</dt>
                <dd>{invoice.invoice_number}</dd>
              </div>
              <div className="detail-item">
                <dt>Amount</dt>
                <dd className="detail-amount">
                  {formatINR(invoice.amount)} <span className="detail-currency">{invoice.currency}</span>
                </dd>
              </div>
              <div className="detail-item">
                <dt>Current status</dt>
                <dd>{statusLabel(invoice.status)}</dd>
              </div>
              <div className="detail-item">
                <dt>Issue date</dt>
                <dd>{formatDate(invoice.issue_date)}</dd>
              </div>
              <div className="detail-item">
                <dt>Due date</dt>
                <dd>
                  {formatDate(invoice.due_date)}
                  {invoice.is_overdue && <span className="overdue-text"> (overdue)</span>}
                </dd>
              </div>
              <div className="detail-item detail-item-wide">
                <dt>Description</dt>
                <dd>{invoice.description?.trim() ? invoice.description : 'No description provided.'}</dd>
              </div>
              <div className="detail-item">
                <dt>Created</dt>
                <dd>{formatDateTime(invoice.created_at)}</dd>
              </div>
              <div className="detail-item">
                <dt>Last updated</dt>
                <dd>{formatDateTime(invoice.updated_at)}</dd>
              </div>
            </dl>
          )}
        </section>

        <aside className="card action-card">
          <div className="card-header">
            <h2>Actions</h2>
          </div>

          {invoice.status === 'draft' && (
            <>
              <p className="card-note">
                Only draft invoices can be edited. Submit this invoice for approval when it is
                ready for review.
              </p>
              <button
                type="button"
                className="btn btn-primary btn-block"
                disabled={actionPending}
                onClick={() => void transition('pending_approval')}
              >
                {actionPending ? 'Submitting...' : 'Submit for approval'}
              </button>
            </>
          )}

          {invoice.status === 'pending_approval' && (
            <>
              <p className="card-note">
                This invoice is awaiting review. Approve it or reject it. Rejection is final.
              </p>
              {confirmReject ? (
                <div className="confirm-box">
                  <p>Reject this invoice? This cannot be undone.</p>
                  <div className="form-actions">
                    <button
                      type="button"
                      className="btn btn-secondary"
                      disabled={actionPending}
                      onClick={() => setConfirmReject(false)}
                    >
                      Cancel
                    </button>
                    <button
                      type="button"
                      className="btn btn-danger"
                      disabled={actionPending}
                      onClick={() => void transition('rejected')}
                    >
                      {actionPending ? 'Rejecting...' : 'Confirm rejection'}
                    </button>
                  </div>
                </div>
              ) : (
                <div className="action-stack">
                  <button
                    type="button"
                    className="btn btn-primary btn-block"
                    disabled={actionPending}
                    onClick={() => void transition('approved')}
                  >
                    {actionPending ? 'Working...' : 'Approve invoice'}
                  </button>
                  <button
                    type="button"
                    className="btn btn-danger-outline btn-block"
                    disabled={actionPending}
                    onClick={() => setConfirmReject(true)}
                  >
                    Reject invoice
                  </button>
                </div>
              )}
            </>
          )}

          {invoice.status === 'approved' && (
            <>
              <p className="card-note">
                This invoice is approved. Marking it as paid records the obligation as settled.
                No actual payment is executed.
              </p>
              <button
                type="button"
                className="btn btn-primary btn-block"
                disabled={actionPending}
                onClick={() => void transition('paid')}
              >
                {actionPending ? 'Updating...' : 'Mark as paid'}
              </button>
            </>
          )}

          {invoice.status === 'rejected' && (
            <p className="card-note">This invoice was rejected. Rejected invoices are final.</p>
          )}

          {invoice.status === 'paid' && (
            <p className="card-note">
              This invoice is marked as paid. No bank transfer or payment execution was performed.
            </p>
          )}
        </aside>
      </div>
    </div>
  )
}
