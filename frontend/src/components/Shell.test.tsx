import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from '../test/server'
import App from '../App'

const signedIn = () => http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' }))

function renderApp() {
  render(
    <MemoryRouter initialEntries={['/weekly']}>
      <App />
    </MemoryRouter>,
  )
  return screen.findByRole('navigation', { name: 'Main' })
}

describe('sidebar version', () => {
  it('shows the version once the request returns and hides it when collapsed', async () => {
    server.use(signedIn(), http.get('/api/health', () => HttpResponse.json({ status: 'ok', version: '1.2.3' })))
    await renderApp()
    expect(await screen.findByText('v1.2.3')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Collapse menu' }))
    expect(screen.queryByText('v1.2.3')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Expand menu' }))
    expect(await screen.findByText('v1.2.3')).toBeInTheDocument()
  })

  it('requests the version once, not again when navigating to another page', async () => {
    let calls = 0
    server.use(
      signedIn(),
      http.get('/api/health', () => {
        calls += 1
        return HttpResponse.json({ status: 'ok', version: '1.2.3' })
      }),
    )
    await renderApp()
    expect(await screen.findByText('v1.2.3')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('link', { name: /Market/ }))
    expect(await screen.findByRole('heading', { name: /Market/ })).toBeInTheDocument()
    expect(screen.getByText('v1.2.3')).toBeInTheDocument()
    expect(calls).toBe(1)
  })

  it('shows nothing and still renders when the request fails', async () => {
    server.use(signedIn(), http.get('/api/health', () => HttpResponse.error()))
    const nav = await renderApp()
    expect(nav).toBeInTheDocument()
    expect(await screen.findByRole('searchbox', { name: 'Search for a ticker' })).toBeInTheDocument()
    expect(screen.queryByText(/^v\d/)).not.toBeInTheDocument()
    expect(screen.queryByText('vunknown')).not.toBeInTheDocument()
  })
})
