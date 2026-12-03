import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'

export default function RequireAuth() {
  const { state } = useAuth()
  const { search } = useLocation()
  const error = new URLSearchParams(search).get('error')
  if (state.status === 'loading') return <p>Loading…</p>
  if (state.status === 'signedOut') {
    const to = error ? `/login?error=${encodeURIComponent(error)}` : '/login'
    return <Navigate to={to} replace />
  }
  return <Outlet />
}
