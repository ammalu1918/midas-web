import { Navigate, Outlet } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'

export default function RequireAuth() {
  const { state } = useAuth()
  if (state.status === 'loading') return <p>Loading…</p>
  if (state.status === 'signedOut') return <Navigate to="/login" replace />
  return <Outlet />
}
