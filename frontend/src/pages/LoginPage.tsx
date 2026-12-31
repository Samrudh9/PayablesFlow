import { useState, type FormEvent } from 'react'
import { ApiError, login } from '../api'
import { ErrorBanner } from '../components/StateViews'

interface LoginPageProps {
  onLoggedIn: (email: string) => void
}

export function LoginPage({ onLoggedIn }: LoginPageProps) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (submitting) {
      return
    }
    setError(null)
    if (!email.trim() || !password) {
      setError('Enter your email and password.')
      return
    }
    setSubmitting(true)
    try {
      const user = await login(email.trim(), password)
      onLoggedIn(user.email)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not sign in.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="auth-screen">
      <div className="login-card">
        <div className="login-brand">
          <span className="brand-mark">P</span>
          <span>
            <strong>PayablesFlow</strong>
            <small>Payables workspace</small>
          </span>
        </div>
        <div className="login-header">
          <h1>Sign in</h1>
          <p>Use the demo account configured for this deployment.</p>
        </div>
        <form className="form" onSubmit={handleSubmit} noValidate>
          {error && <ErrorBanner message={error} />}
          <div className="form-field">
            <label htmlFor="login-email">Email</label>
            <input
              id="login-email"
              type="email"
              autoComplete="username"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="demo@payablesflow.app"
              disabled={submitting}
              required
            />
          </div>
          <div className="form-field">
            <label htmlFor="login-password">Password</label>
            <input
              id="login-password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              disabled={submitting}
              required
            />
          </div>
          <button type="submit" className="btn btn-primary btn-block" disabled={submitting}>
            {submitting ? 'Signing in...' : 'Sign in'}
          </button>
        </form>
        <p className="login-note">
          Session cookies are HttpOnly and are never stored in browser JavaScript.
        </p>
      </div>
    </div>
  )
}
