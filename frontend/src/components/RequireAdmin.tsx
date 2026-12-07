import { Navigate, Outlet } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'

/** Inside RequireAuth: a signed-in person who is not an Administrator goes to the start page. */
export default function RequireAdmin() {
  const { state } = useAuth()
  if (state.status === 'loading') return <p>Loading…</p>
  if (state.status !== 'signedIn' || !state.isAdmin) return <Navigate to="/" replace />
  return <Outlet />
}
