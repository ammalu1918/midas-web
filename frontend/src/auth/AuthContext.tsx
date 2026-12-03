import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { ApiError, getMe, logout as apiLogout } from '../api/client'

export type AuthState =
  | { status: 'loading' }
  | { status: 'signedOut' }
  | { status: 'signedIn'; email: string }

interface AuthValue {
  state: AuthState
  signOut: () => Promise<void>
  /** Call when any API request fails; a 401 moves to signedOut. */
  handleApiError: (err: unknown) => void
}

const AuthContext = createContext<AuthValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ status: 'loading' })

  useEffect(() => {
    let active = true
    getMe()
      .then((me) => active && setState({ status: 'signedIn', email: me.email }))
      .catch(() => active && setState({ status: 'signedOut' }))
    return () => {
      active = false
    }
  }, [])

  const handleApiError = useCallback((err: unknown) => {
    if (err instanceof ApiError && err.status === 401) setState({ status: 'signedOut' })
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
