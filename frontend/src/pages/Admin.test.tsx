import { afterEach, describe, expect, it } from 'vitest'
import { useEffect } from 'react'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Navigate, Route, Routes } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from '../test/server'
import App from '../App'
import { AuthProvider, useAuth } from '../auth/AuthContext'
import { getAdminUsers } from '../api/client'
import RequireAdmin from '../components/RequireAdmin'
import RequireAuth from '../components/RequireAuth'
import Shell from '../components/Shell'

const signedOut = () =>
  http.get('/api/me', () =>
    HttpResponse.json({ error: { code: 'UNAUTHENTICATED', message: 'Not signed in' } }, { status: 401 }),
  )
const me = (is_admin?: boolean) =>
  http.get('/api/me', () =>
    HttpResponse.json(is_admin === undefined ? { email: 'a@example.com' } : { email: 'a@example.com', is_admin }),
  )
const forbidden = () =>
  HttpResponse.json({ error: { code: 'FORBIDDEN', message: 'Administrators only.' } }, { status: 403 })

// What the pages behind the admin route and the weekly page ask for.
const quietPages = () => [
  http.get('/api/models', () => HttpResponse.json({ allowed: [], default: '', default_analyst: '' })),
  http.get('/api/admin/users', () => HttpResponse.json({ users: [] })),
  http.get('/api/admin/audit', () => HttpResponse.json({ entries: [] })),
]

const adminRequests: string[] = []
function trackAdminRequests() {
  server.events.on('request:start', ({ request }) => {
    const { pathname } = new URL(request.url)
    if (pathname.startsWith('/api/admin/')) adminRequests.push(`${request.method} ${pathname}`)
  })
}
afterEach(() => {
  server.events.removeAllListeners()
  adminRequests.length = 0
})

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

describe('admin page access', () => {
  it('shows an Administrator the Admin link and the Admin page', async () => {
    server.use(me(true), ...quietPages())
    renderAt('/weekly')
    const link = await screen.findByRole('link', { name: /Admin/ })
    expect(link).toHaveAttribute('href', '/admin')
    await userEvent.click(link)
    expect(await screen.findByRole('heading', { name: 'Admin' })).toBeInTheDocument()
  })

  it('gives a non-administrator no Admin link', async () => {
    server.use(me(false), ...quietPages())
    renderAt('/weekly')
    expect(await screen.findByRole('heading', { name: 'Weekly top 10' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Admin/ })).not.toBeInTheDocument()
  })

  it('treats a /api/me without is_admin as non-administrator', async () => {
    server.use(me(), ...quietPages())
    renderAt('/weekly')
    expect(await screen.findByRole('heading', { name: 'Weekly top 10' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Admin/ })).not.toBeInTheDocument()
  })

  it('redirects a non-administrator from /admin to the Weekly page, signed in, with no admin request', async () => {
    trackAdminRequests()
    server.use(me(false), ...quietPages())
    renderAt('/admin')
    expect(await screen.findByRole('heading', { name: 'Weekly top 10' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Admin' })).not.toBeInTheDocument()
    expect(screen.getByText('a@example.com')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Sign out' })).toBeInTheDocument()
    expect(adminRequests).toEqual([])
  })

  it('sends a signed-out visitor to /admin to the sign-in screen', async () => {
    trackAdminRequests()
    server.use(signedOut(), ...quietPages())
    renderAt('/admin')
    expect(await screen.findByRole('link', { name: 'Sign in with Google' })).toBeInTheDocument()
    expect(adminRequests).toEqual([])
  })

  it('carries the error through the whole redirect chain from /admin to the sign-in screen', async () => {
    server.use(signedOut(), ...quietPages())
    renderAt('/admin?error=not_allowed')
    expect(await screen.findByText('This Google account is not allowed.')).toBeInTheDocument()
  })
})

describe('a 403 FORBIDDEN from an admin call', () => {
  // The admin page itself comes later; this stands in for it, inside the real guards and shell.
  function AdminCall() {
    const { handleApiError } = useAuth()
    useEffect(() => {
      getAdminUsers().catch(handleApiError)
    }, [handleApiError])
    return <h1>Admin</h1>
  }

  it('hides the Admin link and redirects to the Weekly page, still signed in', async () => {
    server.use(me(true), http.get('/api/admin/users', forbidden), ...quietPages().slice(0, 1))
    render(
      <MemoryRouter initialEntries={['/admin']}>
        <AuthProvider>
          <Routes>
            <Route element={<RequireAuth />}>
              <Route element={<Shell />}>
                <Route path="/" element={<Navigate to="/weekly" replace />} />
                <Route path="/weekly" element={<h1>Weekly top 10</h1>} />
                <Route element={<RequireAdmin />}>
                  <Route path="/admin" element={<AdminCall />} />
                </Route>
              </Route>
            </Route>
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    )
    expect(await screen.findByRole('heading', { name: 'Weekly top 10' })).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByRole('link', { name: /Admin/ })).not.toBeInTheDocument())
    expect(screen.queryByRole('heading', { name: 'Admin' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Sign out' })).toBeInTheDocument()
  })

  it('does not sign the person out', async () => {
    server.use(me(true), http.get('/api/admin/users', forbidden))
    function Probe() {
      const { state, handleApiError } = useAuth()
      useEffect(() => {
        getAdminUsers().catch(handleApiError)
      }, [handleApiError])
      return <p>{state.status === 'signedIn' ? (state.isAdmin ? 'admin' : 'not admin') : state.status}</p>
    }
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    )
    expect(await screen.findByText('not admin')).toBeInTheDocument()
  })
})
