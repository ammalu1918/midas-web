import { describe, expect, it } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from './test/server'
import App from './App'

const signedOut = () =>
  http.get('/api/me', () =>
    HttpResponse.json({ error: { code: 'unauthorized', message: 'Not signed in' } }, { status: 401 }),
  )
const signedIn = () => http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' }))

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

describe('auth flow', () => {
  it('shows a Sign in with Google link for a signed-out user', async () => {
    server.use(signedOut())
    renderAt('/login')
    const link = await screen.findByRole('link', { name: 'Sign in with Google' })
    expect(link).toHaveAttribute('href', '/auth/login')
  })

  it('redirects a signed-out visit to /weekly to the login page', async () => {
    server.use(signedOut())
    renderAt('/weekly')
    expect(await screen.findByRole('link', { name: 'Sign in with Google' })).toBeInTheDocument()
  })

  it('shows a message for ?error=not_allowed', async () => {
    server.use(signedOut())
    renderAt('/login?error=not_allowed')
    expect(await screen.findByText('This Google account is not allowed.')).toBeInTheDocument()
  })

  it('shows a message for ?error=login_failed', async () => {
    server.use(signedOut())
    renderAt('/login?error=login_failed')
    expect(await screen.findByText('Sign-in failed. Please try again.')).toBeInTheDocument()
  })

  it('shows email, nav links and signs out with the CSRF header', async () => {
    let header: string | null = null
    let called = false
    server.use(
      signedIn(),
      http.post('/auth/logout', ({ request }) => {
        called = true
        header = request.headers.get('X-Requested-With')
        return new HttpResponse(null, { status: 204 })
      }),
    )
    renderAt('/weekly')
    expect(await screen.findByText('a@example.com')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Weekly top 10' })).toHaveAttribute('href', '/weekly')
    expect(screen.getByRole('link', { name: 'Watchlist' })).toHaveAttribute('href', '/watchlist')
    await userEvent.click(screen.getByRole('button', { name: 'Sign out' }))
    await waitFor(() => expect(called).toBe(true))
    expect(header).toBe('midas-web')
    expect(await screen.findByRole('link', { name: 'Sign in with Google' })).toBeInTheDocument()
  })

  it('redirects / to /weekly when signed in', async () => {
    server.use(signedIn())
    renderAt('/')
    expect(await screen.findByRole('heading', { name: 'Weekly top 10' })).toBeInTheDocument()
  })
})
