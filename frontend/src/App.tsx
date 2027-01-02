import { useEffect, useState } from 'react'
import { Route, Routes, useNavigate } from 'react-router-dom'
import { ApiError, getMe, logout } from './api'
import { Layout } from './components/Layout'
import { ErrorBanner, LoadingState } from './components/StateViews'
import { DashboardPage } from './pages/DashboardPage'
import { InvoiceDetailPage } from './pages/InvoiceDetailPage'
import { InvoicesPage } from './pages/InvoicesPage'
import { LoginPage } from './pages/LoginPage'
import { VendorDetailPage } from './pages/VendorDetailPage'
import { VendorsPage } from './pages/VendorsPage'

type AuthState =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'unauthenticated' }
  | { status: 'authenticated'; email: string }

export default function App() {
  const navigate = useNavigate()
  const [auth, setAuth] = useState<AuthState>({ status: 'loading' })
  const [authReloadToken, setAuthReloadToken] = useState(0)
  const [authNotice, setAuthNotice] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    getMe()
      .then((user) => {
        if (!cancelled) {
          setAuth({ status: 'authenticated', email: user.email })
        }
      })
      .catch((err: unknown) => {
        if (cancelled) {
          return
        }
        if (err instanceof ApiError && err.status === 401) {
          setAuth({ status: 'unauthenticated' })
        } else {
          setAuth({
            status: 'error',
            message: err instanceof ApiError ? err.message : 'Could not reach the PayablesFlow API.',
          })
        }
      })
    return () => {
      cancelled = true
    }
  }, [authReloadToken])

  if (auth.status === 'loading') {
    return (
      <div className="auth-screen">
        <LoadingState label="Checking session..." />
      </div>
    )
  }

  if (auth.status === 'error') {
    return (
      <div className="auth-screen">
        <div className="login-card">
          <ErrorBanner
            message={auth.message}
            onRetry={() => {
              setAuth({ status: 'loading' })
              setAuthReloadToken((token) => token + 1)
            }}
          />
        </div>
      </div>
    )
  }

  if (auth.status === 'unauthenticated') {
    return (
      <LoginPage
        onLoggedIn={(email) => {
          setAuthNotice(null)
          navigate('/', { replace: true })
          setAuth({ status: 'authenticated', email })
        }}
        onRegistered={(email) => {
          setAuthNotice('Account created. Your workspace is ready.')
          navigate('/', { replace: true })
          setAuth({ status: 'authenticated', email })
        }}
      />
    )
  }

  function handleLogout() {
    void logout()
      .catch(() => undefined)
      .finally(() => {
        setAuthNotice(null)
        setAuth({ status: 'unauthenticated' })
      })
  }

  return (
    <Routes>
      <Route
        element={
          <Layout
            userEmail={auth.email}
            onLogout={handleLogout}
            notice={authNotice}
            onDismissNotice={() => setAuthNotice(null)}
          />
        }
      >
        <Route path="/" element={<DashboardPage />} />
        <Route path="/invoices" element={<InvoicesPage />} />
        <Route path="/invoices/:invoiceId" element={<InvoiceDetailPage />} />
        <Route path="/vendors" element={<VendorsPage />} />
        <Route path="/vendors/:vendorId" element={<VendorDetailPage />} />
        <Route
          path="*"
          element={
            <div className="page">
              <div className="empty-state">
                <h3>Page not found</h3>
                <p>The page you requested does not exist.</p>
                <a className="btn btn-primary" href="/">
                  Back to dashboard
                </a>
              </div>
            </div>
          }
        />
      </Route>
    </Routes>
  )
}
