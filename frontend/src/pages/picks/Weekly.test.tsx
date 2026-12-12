import { describe, expect, it } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from '../../test/server'
import { AuthProvider, useAuth } from '../../auth/AuthContext'
import Weekly from './Weekly'

function Probe() {
  const { state } = useAuth()
  return <div data-testid="auth">{state.status}</div>
}

function renderPage(pollMs = 10) {
  server.use(http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })))
  return render(
    <MemoryRouter>
      <AuthProvider>
        <Probe />
        <Weekly pollMs={pollMs} />
      </AuthProvider>
    </MemoryRouter>,
  )
}

const start = (status = 'queued') =>
  http.post('/api/reports/weekly', () =>
    HttpResponse.json({ id: 'j1', kind: 'weekly', status }, { status: 202 }),
  )

const job = (status: string, extra: object = {}) =>
  HttpResponse.json({ id: 'j1', kind: 'weekly', status, ...extra })

describe('Weekly page', () => {
  it('shows progress while running, then renders the markdown report', async () => {
    let polls = 0
    server.use(
      start(),
      http.get('/api/jobs/j1', () => {
        polls++
        return polls < 3
          ? job('running')
          : job('completed', { report: { markdown: '# Top picks\n\n- AAA\n- BBB' } })
      }),
    )
    renderPage(150) // long enough that the queued state cannot be missed
    const button = screen.getByRole('button', { name: "Get the weekly top 10" })
    await userEvent.click(button)
    expect(await screen.findByText('Queued…')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /top 10/ })).toBeDisabled()
    expect(await screen.findByRole('heading', { name: 'Top picks' })).toBeInTheDocument()
    expect(screen.getAllByRole('listitem')).toHaveLength(2)
    expect(screen.queryByText(/Researching/)).not.toBeInTheDocument()
  })

  it('shows the researching message when running', async () => {
    server.use(start(), http.get('/api/jobs/j1', () => job('running')))
    renderPage()
    await userEvent.click(screen.getByRole('button', { name: "Get the weekly top 10" }))
    expect(await screen.findByText('Researching, this can take a few minutes…')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /top 10/ })).toBeDisabled()
  })

  it('stops polling after completion', async () => {
    let polls = 0
    server.use(
      start(),
      http.get('/api/jobs/j1', () => {
        polls++
        return job('completed', { report: { markdown: 'done text' } })
      }),
    )
    renderPage()
    await userEvent.click(screen.getByRole('button', { name: "Get the weekly top 10" }))
    await screen.findByText('done text')
    const seen = polls
    await new Promise((r) => setTimeout(r, 120))
    expect(polls).toBe(seen)
  })

  it('does not execute or render embedded HTML', async () => {
    server.use(
      start('completed'),
      http.get('/api/jobs/j1', () =>
        job('completed', {
          report: { markdown: 'Hello <script>window.__pwn=1</script> <img src=x onerror="window.__pwn=1"> [l](https://e.com)' },
        }),
      ),
    )
    const { container } = renderPage()
    await userEvent.click(screen.getByRole('button', { name: "Get the weekly top 10" }))
    await screen.findByText(/Hello/)
    expect(container.querySelector('script')).toBeNull()
    expect(container.querySelector('img')).toBeNull()
    expect((window as unknown as { __pwn?: number }).__pwn).toBeUndefined()
    const link = screen.getByRole('link', { name: 'l' })
    expect(link).toHaveAttribute('rel', 'noopener noreferrer')
  })

  it('does not render markdown images', async () => {
    server.use(
      start('completed'),
      http.get('/api/jobs/j1', () =>
        job('completed', { report: { markdown: 'Chart ![pic](https://evil.example/t.png) end' } }),
      ),
    )
    const { container } = renderPage()
    await userEvent.click(screen.getByRole('button', { name: "Get the weekly top 10" }))
    await screen.findByText(/Chart/)
    expect(container.querySelector('img')).toBeNull()
  })

  it('shows the failure message and retries', async () => {
    let calls = 0
    server.use(
      http.post('/api/reports/weekly', () => {
        calls++
        return HttpResponse.json({ id: 'j1', kind: 'weekly', status: 'queued' }, { status: 202 })
      }),
      http.get('/api/jobs/j1', () =>
        calls < 2
          ? job('failed', { message: 'Agent unavailable' })
          : job('completed', { report: { markdown: 'recovered' } }),
      ),
    )
    renderPage()
    await userEvent.click(screen.getByRole('button', { name: "Get the weekly top 10" }))
    expect(await screen.findByText('Agent unavailable')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('recovered')).toBeInTheDocument()
    expect(calls).toBe(2)
  })

  it('signs the user out on a 401 while polling', async () => {
    server.use(
      start(),
      http.get('/api/jobs/j1', () =>
        HttpResponse.json({ error: { code: 'unauthorized', message: 'no' } }, { status: 401 }),
      ),
    )
    renderPage()
    await waitFor(() => expect(screen.getByTestId('auth')).toHaveTextContent('signedIn'))
    await userEvent.click(screen.getByRole('button', { name: "Get the weekly top 10" }))
    await waitFor(() => expect(screen.getByTestId('auth')).toHaveTextContent('signedOut'))
  })
})
