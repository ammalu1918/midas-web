import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { ApiError, getMe, logout as apiLogout } from '../api/client'

export type AuthState =
  | { status: 'loading' }
  | { status: 'signedOut' }
  | { status: 'signedIn'; email: string; isAdmin: boolean }

interface AuthValue {
  state: AuthState
  signOut: () => Promise<void>
  /** Call when any API request fails; a 401 moves to signedOut, a 403 FORBIDDEN from an admin call drops the admin role. */
  handleApiError: (err: unknown) => void
}

const AuthContext = createContext<AuthValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ status: 'loading' })

  useEffect(() => {
    let active = true
    getMe()
      .then((me) => active && setState({ status: 'signedIn', email: me.email, isAdmin: me.is_admin === true }))
      .catch(() => active && setState({ status: 'signedOut' }))
    return () => {
      active = false
    }
  }, [])

  const handleApiError = useCallback((err: unknown) => {
    if (!(err instanceof ApiError)) return
    if (err.status === 401) setState({ status: 'signedOut' })
    else if (err.status === 403 && err.code === 'FORBIDDEN' && err.path?.startsWith('/api/admin/'))
      setState((s) => (s.status === 'signedIn' && s.isAdmin ? { ...s, isAdmin: false } : s))
  }, [])

  const signOut = useCallback(async () => {
    try {
      await apiLogout()
    } catch (err) {
      handleApiError(err)
      return
    }
    setState({ status: 'signedOut' })
  }, [handleApiError])

  const value = useMemo(() => ({ state, signOut, handleApiError }), [state, signOut, handleApiError])
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthValue {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
