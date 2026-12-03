import { useState } from 'react'
import type { FormEvent } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'

export default function Shell() {
  const { state, signOut } = useAuth()
  const navigate = useNavigate()
  const [query, setQuery] = useState('')

  // Only fills in the ticker page: a report costs agent time, so the user still starts it.
  const search = (e: FormEvent) => {
    e.preventDefault()
    const symbol = query.trim()
    if (!symbol) return
    setQuery('')
    void navigate(`/ticker?symbol=${encodeURIComponent(symbol)}`)
  }

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">M</span>
          <span>
            Midas
            <small>Stock research</small>
          </span>
        </div>
        <nav aria-label="Main">
          <NavLink to="/weekly">Weekly top 10</NavLink>
          <NavLink to="/ticker">Ticker</NavLink>
        </nav>
      </aside>
      <div className="content">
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
            <span>{state.status === 'signedIn' ? state.email : ''}</span>
            <button type="button" className="secondary" onClick={() => void signOut()}>
              Sign out
            </button>
          </div>
        </header>
        <main>
          <Outlet />
        </main>
      </div>
    </div>
  )
}
