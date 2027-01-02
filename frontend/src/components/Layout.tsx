import { useState } from 'react'
import { Link, NavLink, Outlet } from 'react-router-dom'
import { SuccessBanner } from './StateViews'

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', end: true },
  { to: '/invoices', label: 'Invoices', end: false },
  { to: '/vendors', label: 'Vendors', end: false },
]

interface LayoutProps {
  userEmail: string
  onLogout: () => void
  notice?: string | null
  onDismissNotice?: () => void
}

export function Layout({ userEmail, onLogout, notice, onDismissNotice }: LayoutProps) {
  const [navOpen, setNavOpen] = useState(false)

  return (
    <div className="app-shell">
      <header className="mobile-topbar">
        <button
          type="button"
          className="icon-btn menu-btn"
          aria-label="Toggle navigation"
          onClick={() => setNavOpen((open) => !open)}
        >
          <span aria-hidden="true">&#9776;</span>
        </button>
        <Link to="/" className="mobile-brand" onClick={() => setNavOpen(false)}>
          PayablesFlow
        </Link>
      </header>

      {navOpen && (
        <div className="sidebar-overlay" role="presentation" onClick={() => setNavOpen(false)} />
      )}

      <aside className={`sidebar${navOpen ? ' sidebar-open' : ''}`}>
        <Link to="/" className="brand" onClick={() => setNavOpen(false)}>
          <span className="brand-mark">P</span>
          <span className="brand-text">
            <strong>PayablesFlow</strong>
            <small>Payables workspace</small>
          </span>
        </Link>

        <nav className="nav" aria-label="Main navigation">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) => `nav-link${isActive ? ' nav-link-active' : ''}`}
              onClick={() => setNavOpen(false)}
            >
              {item.label}
            </NavLink>
          ))}
        </nav>

        <div className="sidebar-footer">
          <p className="signed-in-label">Signed in as</p>
          <p className="signed-in-email">{userEmail}</p>
          <button type="button" className="signout-btn" onClick={onLogout}>
            Sign out
          </button>
          <p className="sidebar-note">
            Records are created and updated by Claude through MCP and displayed from the same
            database.
          </p>
        </div>
      </aside>

      <main className="main">
        <div className="content">
          {notice && (
            <div className="page-notice">
              <SuccessBanner message={notice} />
              {onDismissNotice && (
                <button
                  type="button"
                  className="btn btn-small btn-secondary"
                  onClick={onDismissNotice}
                >
                  Dismiss
                </button>
              )}
            </div>
          )}
          <Outlet />
        </div>
      </main>
    </div>
  )
}
