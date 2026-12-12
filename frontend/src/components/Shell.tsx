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

/** The menu by what each page is for: [path, name, icon]. A new page is one line here. */
const MENU: { title: string; items: [string, string, string][] }[] = [
  {
    title: 'Picks',
    items: [
      ['/weekly', 'Weekly top 10', '★'],
      ['/review', 'Weekly review', '✓'],
      ['/day-plan', 'Day plan', '◷'],
    ],
  },
  {
    title: 'Research',
    items: [
      ['/week-ahead', 'Week ahead', '▤'],
      ['/market', 'Market', '⇅'],
      ['/watchlist', 'Watchlist', '◎'],
    ],
  },
  {
    title: 'Performance',
    items: [
      ['/plan', 'My plan', '◈'],
      ['/portfolio', 'Paper portfolio', '◫'],
      ['/track-record', 'Track record', '↗'],
      ['/history', 'History', '≡'],
    ],
  },
  { title: 'Account', items: [['/costs', 'Token costs', '$']] },
]

export default function Shell() {
  const { state, signOut } = useAuth()
  const navigate = useNavigate()
  const [query, setQuery] = useState('')
  const onAdmin = useLocation().pathname.startsWith('/admin')
  const admin = state.status === 'signedIn' && state.isAdmin
  const [finished] = useState(() => new Map<string, Pending>())
  const [theme, setTheme] = usePreference<Theme>('midas.theme', 'system', isTheme)
  const [collapsed, setCollapsed] = usePreference('midas.sidebar.collapsed', false, isBoolean)

  useEffect(() => {
    document.documentElement.dataset.theme = theme
  }, [theme])

  // Only opens the stock's page: a report costs agent time, so the user still starts it.
  const search = (e: FormEvent) => {
    e.preventDefault()
    const symbol = query.trim()
    if (!symbol) return
    setQuery('')
    void navigate(`/stocks/${encodeURIComponent(symbol.toUpperCase())}`)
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
          {MENU.map(({ title, items }) => (
            <div className="nav-group" role="group" aria-label={title} key={title}>
              <div className="nav-title" aria-hidden="true">
                {title}
              </div>
              {items.map(([to, name, icon]) => (
                <NavLink to={to} title={name} key={to}>
                  <span className="nav-icon" aria-hidden="true">{icon}</span>
                  <span className="label">{name}</span>
                </NavLink>
              ))}
              {title === 'Account' && admin && (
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
            </div>
          ))}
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
