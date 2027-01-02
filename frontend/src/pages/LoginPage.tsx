import { useState, type FormEvent } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { ApiError, login, register } from '../api'
import { ErrorBanner } from '../components/StateViews'

interface LoginPageProps {
  onLoggedIn: (email: string) => void
  onRegistered?: (email: string) => void
}

type Mode = 'login' | 'register'

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

function passwordChecks(password: string) {
  return {
    length: password.length >= 8,
    uppercase: /[A-Z]/.test(password),
    lowercase: /[a-z]/.test(password),
    number: /[0-9]/.test(password),
  }
}

function validPassword(password: string): boolean {
  const checks = passwordChecks(password)
  return checks.length && checks.uppercase && checks.lowercase && checks.number
}

export function LoginPage({ onLoggedIn, onRegistered }: LoginPageProps) {
  const location = useLocation()
  const navigate = useNavigate()
  const [mode, setMode] = useState<Mode>(() =>
    location.pathname === '/signup' ||
    new URLSearchParams(location.search).get('mode') === 'register'
      ? 'register'
      : 'login',
  )
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [fullName, setFullName] = useState('')
  const [businessName, setBusinessName] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [showConfirmPassword, setShowConfirmPassword] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})
  const [submitting, setSubmitting] = useState(false)

  function switchMode(nextMode: Mode) {
    setMode(nextMode)
    navigate(nextMode === 'register' ? '/signup' : '/', { replace: true })
    setError(null)
    setFieldErrors({})
    setPassword('')
    setConfirmPassword('')
    setShowPassword(false)
    setShowConfirmPassword(false)
  }

  async function handleLoginSubmit() {
    const nextFieldErrors: Record<string, string> = {}
    if (!email.trim()) {
      nextFieldErrors.email = 'Enter your work email.'
    } else if (!EMAIL_PATTERN.test(email.trim())) {
      nextFieldErrors.email = 'Enter a valid email address.'
    }
    if (!password) {
      nextFieldErrors.password = 'Enter your password.'
    }
    setFieldErrors(nextFieldErrors)
    if (Object.keys(nextFieldErrors).length > 0) {
      setError('Please fix the highlighted fields.')
      return
    }
    setError(null)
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

  async function handleRegisterSubmit() {
    const nextFieldErrors: Record<string, string> = {}
    const trimmedName = fullName.trim()
    const trimmedEmail = email.trim()
    const trimmedBusiness = businessName.trim()

    if (trimmedName.length < 2) {
      nextFieldErrors.full_name = 'Enter your full name (at least 2 characters).'
    }
    if (!trimmedEmail) {
      nextFieldErrors.email = 'Enter your work email.'
    } else if (!EMAIL_PATTERN.test(trimmedEmail)) {
      nextFieldErrors.email = 'Enter a valid work email address.'
    }
    if (trimmedBusiness.length < 2) {
      nextFieldErrors.business_name = 'Enter your business or company name.'
    }
    if (!password) {
      nextFieldErrors.password = 'Create a password.'
    } else if (!validPassword(password)) {
      nextFieldErrors.password =
        'Use at least 8 characters with uppercase, lowercase, and a number.'
    }
    if (!confirmPassword) {
      nextFieldErrors.confirm_password = 'Confirm your password.'
    } else if (password !== confirmPassword) {
      nextFieldErrors.confirm_password = 'Passwords do not match.'
    }

    setFieldErrors(nextFieldErrors)
    if (Object.keys(nextFieldErrors).length > 0) {
      setError('Please fix the highlighted fields.')
      return
    }
    setError(null)
    setSubmitting(true)
    try {
      const user = await register({
        full_name: trimmedName,
        email: trimmedEmail,
        business_name: trimmedBusiness,
        password,
      })
      if (onRegistered) {
        onRegistered(user.email)
      } else {
        onLoggedIn(user.email)
      }
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message)
      } else {
        setError('Could not create your account.')
      }
    } finally {
      setSubmitting(false)
    }
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (submitting) {
      return
    }
    if (mode === 'login') {
      await handleLoginSubmit()
    } else {
      await handleRegisterSubmit()
    }
  }

  const checks = passwordChecks(password)

  return (
    <div className="auth-screen">
      <div className={`login-card${mode === 'register' ? ' login-card-wide' : ''}`}>
        <div className="login-brand">
          <span className="brand-mark">P</span>
          <span>
            <strong>PayablesFlow</strong>
            <small>Payables workspace</small>
          </span>
        </div>
        <div className="login-header">
          <h1>{mode === 'login' ? 'Sign in' : 'Create account'}</h1>
          <p>
            {mode === 'login'
              ? 'Sign in to your workspace or use the configured demo account.'
              : 'Set up your business workspace and start managing payables.'}
          </p>
        </div>
        <form className="form" onSubmit={handleSubmit} noValidate>
          {error && <ErrorBanner message={error} />}
          {mode === 'register' && (
            <>
              <div className="form-field">
                <label htmlFor="register-full-name">Full name</label>
                <input
                  id="register-full-name"
                  type="text"
                  autoComplete="name"
                  value={fullName}
                  onChange={(event) => {
                    setFullName(event.target.value)
                    setFieldErrors((current) => ({ ...current, full_name: '' }))
                  }}
                  placeholder="Priya Sharma"
                  disabled={submitting}
                  aria-invalid={Boolean(fieldErrors.full_name)}
                  aria-describedby={fieldErrors.full_name ? 'register-full-name-error' : undefined}
                  required
                />
                {fieldErrors.full_name && (
                  <p className="field-error" id="register-full-name-error">
                    {fieldErrors.full_name}
                  </p>
                )}
              </div>
              <div className="form-field">
                <label htmlFor="register-business">Business name</label>
                <input
                  id="register-business"
                  type="text"
                  autoComplete="organization"
                  value={businessName}
                  onChange={(event) => {
                    setBusinessName(event.target.value)
                    setFieldErrors((current) => ({ ...current, business_name: '' }))
                  }}
                  placeholder="Acme Exports Pvt Ltd"
                  disabled={submitting}
                  aria-invalid={Boolean(fieldErrors.business_name)}
                  aria-describedby={
                    fieldErrors.business_name ? 'register-business-error' : undefined
                  }
                  required
                />
                {fieldErrors.business_name && (
                  <p className="field-error" id="register-business-error">
                    {fieldErrors.business_name}
                  </p>
                )}
              </div>
            </>
          )}
          <div className="form-field">
            <label htmlFor={mode === 'login' ? 'login-email' : 'register-email'}>
              {mode === 'login' ? 'Email' : 'Work email'}
            </label>
            <input
              id={mode === 'login' ? 'login-email' : 'register-email'}
              type="email"
              autoComplete="username"
              value={email}
              onChange={(event) => {
                setEmail(event.target.value)
                setFieldErrors((current) => ({ ...current, email: '' }))
              }}
              placeholder={mode === 'login' ? 'demo@payablesflow.app' : 'you@company.com'}
              disabled={submitting}
              aria-invalid={Boolean(fieldErrors.email)}
              aria-describedby={fieldErrors.email ? 'auth-email-error' : undefined}
              required
            />
            {fieldErrors.email && (
              <p className="field-error" id="auth-email-error">
                {fieldErrors.email}
              </p>
            )}
          </div>
          <div className="form-field">
            <label htmlFor={mode === 'login' ? 'login-password' : 'register-password'}>
              Password
            </label>
            <div className="password-input">
              <input
                id={mode === 'login' ? 'login-password' : 'register-password'}
                type={showPassword ? 'text' : 'password'}
                autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                value={password}
                onChange={(event) => {
                  setPassword(event.target.value)
                  setFieldErrors((current) => ({ ...current, password: '' }))
                }}
                disabled={submitting}
                aria-invalid={Boolean(fieldErrors.password)}
                aria-describedby={
                  fieldErrors.password
                    ? 'auth-password-error'
                    : mode === 'register'
                      ? 'password-requirements'
                      : undefined
                }
                required
              />
              <button
                type="button"
                className="password-toggle"
                onClick={() => setShowPassword((visible) => !visible)}
                aria-label={showPassword ? 'Hide' : 'Show'}
                title={showPassword ? 'Hide password' : 'Show password'}
                disabled={submitting}
              >
                {showPassword ? 'Hide' : 'Show'}
              </button>
            </div>
            {fieldErrors.password && (
              <p className="field-error" id="auth-password-error">
                {fieldErrors.password}
              </p>
            )}
            {mode === 'register' && (
              <ul className="password-requirements" id="password-requirements">
                <li className={checks.length ? 'requirement-met' : ''}>At least 8 characters</li>
                <li className={checks.uppercase ? 'requirement-met' : ''}>One uppercase letter</li>
                <li className={checks.lowercase ? 'requirement-met' : ''}>One lowercase letter</li>
                <li className={checks.number ? 'requirement-met' : ''}>One number</li>
              </ul>
            )}
          </div>
          {mode === 'register' && (
            <div className="form-field">
              <label htmlFor="register-confirm-password">Confirm password</label>
              <div className="password-input">
                <input
                  id="register-confirm-password"
                  type={showConfirmPassword ? 'text' : 'password'}
                  autoComplete="new-password"
                  value={confirmPassword}
                  onChange={(event) => {
                    setConfirmPassword(event.target.value)
                    setFieldErrors((current) => ({ ...current, confirm_password: '' }))
                  }}
                  disabled={submitting}
                  aria-invalid={Boolean(fieldErrors.confirm_password)}
                  aria-describedby={
                    fieldErrors.confirm_password ? 'confirm-password-error' : undefined
                  }
                  required
                />
                <button
                  type="button"
                  className="password-toggle"
                  onClick={() => setShowConfirmPassword((visible) => !visible)}
                  aria-label={showConfirmPassword ? 'Hide confirmation' : 'Show confirmation'}
                  title={showConfirmPassword ? 'Hide password' : 'Show password'}
                  disabled={submitting}
                >
                  {showConfirmPassword ? 'Hide' : 'Show'}
                </button>
              </div>
              {fieldErrors.confirm_password && (
                <p className="field-error" id="confirm-password-error">
                  {fieldErrors.confirm_password}
                </p>
              )}
            </div>
          )}
          <button type="submit" className="btn btn-primary btn-block" disabled={submitting}>
            {mode === 'login'
              ? submitting
                ? 'Signing in...'
                : 'Sign in'
              : submitting
                ? 'Creating account...'
                : 'Create account'}
          </button>
        </form>
        <p className="auth-switch">
          {mode === 'login' ? (
            <>
              New to PayablesFlow?{' '}
              <button type="button" className="text-link auth-link-btn" onClick={() => switchMode('register')}>
                Create an account
              </button>
            </>
          ) : (
            <>
              Already have an account?{' '}
              <button type="button" className="text-link auth-link-btn" onClick={() => switchMode('login')}>
                Back to sign in
              </button>
            </>
          )}
        </p>
        <p className="login-note">
          Session cookies are HttpOnly and are never stored in browser JavaScript.
        </p>
      </div>
    </div>
  )
}
