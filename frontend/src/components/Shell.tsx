import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'
import { FinishedJobs } from '../hooks/useJob'
import type { Pending } from '../hooks/useJob'
import { usePreference } from '../preferences'
import { IndexBar, MarketProvider } from './Market'

type Theme = 'system' | 'light' | 'dark'
const isTheme = (v: unknown): v is Theme => v === 'system' || v === 'light' || v === 'dark'
const isBoolean = (v: unknown): v is boolean => typeof v === 'boolean'

export default function Shell() {
  const { state, signOut } = useAuth()
  const navigate = useNavigate()
  const [query, setQuery] = useState('')
  const onAdmin = useLocation().pathname.startsWith('/admin')
  const [finished] = useState(() => new Map<string, Pending>())
  const [theme, setTheme] = usePreference<Theme>('midas.theme', 'system', isTheme)
  const [collapsed, setCollapsed] = usePreference('midas.sidebar.collapsed', false, isBoolean)

  useEffect(() => {
    document.documentElement.dataset.theme = theme
  }, [theme])

  // Only fills in the ticker page: a report costs agent time, so the user still starts it.
  const search = (e: FormEvent) => {
    e.preventDefault()
    const symbol = query.trim()
    if (!symbol) return
    setQuery('')
    void navigate(`/ticker?symbol=${encodeURIComponent(symbol)}`)
  }

  return (
    <div className={collapsed ? 'app collapsed' : 'app'}>
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">M</span>
          <span>
            Midas
            <small>Stock research</small>
          </span>
        </div>
        <nav aria-label="Main">
          <NavLink to="/weekly" title="Weekly top 10">
            <span className="nav-icon" aria-hidden="true">★</span>
            <span className="label">Weekly top 10</span>
          </NavLink>
          <NavLink to="/market" title="Market">
            <span className="nav-icon" aria-hidden="true">⇅</span>
            <span className="label">Market</span>
          </NavLink>
          <NavLink to="/next-day" title="Next day">
            <span className="nav-icon" aria-hidden="true">▷</span>
            <span className="label">Next day</span>
          </NavLink>
          <NavLink to="/day-plan" title="Day plan">
            <span className="nav-icon" aria-hidden="true">◷</span>
            <span className="label">Day plan</span>
          </NavLink>
          <NavLink to="/ticker" title="Ticker">
            <span className="nav-icon" aria-hidden="true">⌕</span>
            <span className="label">Ticker</span>
          </NavLink>
          <NavLink to="/watchlist" title="Watchlist">
            <span className="nav-icon" aria-hidden="true">◎</span>
            <span className="label">Watchlist</span>
          </NavLink>
          <NavLink to="/history" title="History">
            <span className="nav-icon" aria-hidden="true">≡</span>
            <span className="label">History</span>
          </NavLink>
          <NavLink to="/track-record" title="Track record">
            <span className="nav-icon" aria-hidden="true">↗</span>
            <span className="label">Track record</span>
          </NavLink>
          <NavLink to="/portfolio" title="Paper portfolio">
            <span className="nav-icon" aria-hidden="true">◫</span>
            <span className="label">Paper portfolio</span>
          </NavLink>
          <NavLink to="/costs" title="Token costs">
            <span className="nav-icon" aria-hidden="true">$</span>
            <span className="label">Token costs</span>
          </NavLink>
          {state.status === 'signedIn' && state.isAdmin && (
            <>
              <NavLink to="/admin/users" title="Admin" className={onAdmin ? 'active' : ''}>
                <span className="nav-icon" aria-hidden="true">⚙</span>
                <span className="label">Admin</span>
              </NavLink>
              {/* No room for a menu when only icons show: the pages link to each other. */}
              {onAdmin && !collapsed && (
                <>
                  <NavLink to="/admin/users" className={({ isActive }) => (isActive ? 'sub active' : 'sub')}>
                    Users
                  </NavLink>
                  <NavLink to="/admin/audit" className={({ isActive }) => (isActive ? 'sub active' : 'sub')}>
                    Audit
                  </NavLink>
                </>
              )}
            </>
          )}
        </nav>
        <button
          type="button"
          className="collapse"
          aria-label={collapsed ? 'Expand menu' : 'Collapse menu'}
          aria-expanded={!collapsed}
          onClick={() => setCollapsed(!collapsed)}
        >
          {collapsed ? '›' : '‹'}
        </button>
      </aside>
      <MarketProvider>
        <div className="content">
          <IndexBar />
          <header className="topbar">
            <form role="search" onSubmit={search}>
              <input
                type="search"
                aria-label="Search for a ticker"
                placeholder="Search a ticker, e.g. AAPL"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                autoComplete="off"
              />
            </form>
            <div className="account">
              <select aria-label="Theme" value={theme} onChange={(e) => setTheme(e.target.value as Theme)}>
                <option value="system">System theme</option>
                <option value="light">Light</option>
                <option value="dark">Dark</option>
              </select>
              <span>{state.status === 'signedIn' ? state.email : ''}</span>
              <button type="button" className="secondary" onClick={() => void signOut()}>
                Sign out
              </button>
            </div>
          </header>
          <main>
            <FinishedJobs.Provider value={finished}>
              <Outlet />
            </FinishedJobs.Provider>
          </main>
        </div>
      </MarketProvider>
    </div>
  )
}
