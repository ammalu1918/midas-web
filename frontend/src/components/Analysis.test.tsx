import { describe, expect, it } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { server } from '../test/server'
import { AuthProvider, useAuth } from '../auth/AuthContext'
import { AnalysisResult, useAnalysis } from './Analysis'

function Probe() {
  const { state } = useAuth()
  return <div data-testid="auth">{state.status}</div>
}

function Page({ symbol }: { symbol: string }) {
  const analysis = useAnalysis(10)
  return (
    <>
      <button type="button" disabled={analysis.running} onClick={() => analysis.run(symbol)}>
        Analyze
      </button>
      <AnalysisResult analysis={analysis} />
    </>
  )
}

function renderPage(symbol = 'AAPL') {
  server.use(http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })))
  return render(
    <AuthProvider>
      <Probe />
      <Page symbol={symbol} />
    </AuthProvider>,
  )
}

const submit = () => userEvent.click(screen.getByRole('button', { name: 'Analyze' }))

const received: unknown[] = []

const start = (status = 'queued') =>
  http.post('/api/reports/ticker', async ({ request }) => {
    received.push(await request.json())
    return HttpResponse.json({ id: 't1', kind: 'ticker', status }, { status: 202 })
  })

const job = (status: string, extra: object = {}) =>
  HttpResponse.json({ id: 't1', kind: 'ticker', status, ...extra })

describe('analysis of one symbol', () => {
  it('sends the symbol, shows progress, then the report', async () => {
    received.length = 0
    let polls = 0
    server.use(
      start(),
      http.get('/api/jobs/t1', () => {
        polls++
        return polls < 3
          ? job('running')
          : job('completed', { report: { markdown: '# AAPL report\n\n- strong' } })
      }),
    )
    renderPage()
    await submit()
    // "Queued" is gone within one poll: the next stage is what can be waited for.
    expect(await screen.findByText('Researching, this can take a few minutes…')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Analyze' })).toBeDisabled()
    expect(await screen.findByRole('heading', { name: 'AAPL report' })).toBeInTheDocument()
    expect(received).toEqual([{ ticker: 'AAPL' }])
  })

  it('shows the researching message when running', async () => {
    server.use(start(), http.get('/api/jobs/t1', () => job('running')))
    renderPage()
    await submit()
    expect(await screen.findByText('Researching, this can take a few minutes…')).toBeInTheDocument()
  })

  it('shows the backend message for a rejected ticker', async () => {
    server.use(
      start(),
      http.get('/api/jobs/t1', () => job('rejected', { message: 'That ticker is not covered.' })),
    )
    renderPage('ZZZZ')
    await submit()
    expect(await screen.findByText('That ticker is not covered.')).toBeInTheDocument()
  })

  it('shows a friendly message on 429 TOO_MANY_JOBS', async () => {
    server.use(
      http.post('/api/reports/ticker', () =>
        HttpResponse.json({ error: { code: 'TOO_MANY_JOBS', message: 'busy' } }, { status: 429 }),
      ),
    )
    renderPage()
    await submit()
    expect(
      await screen.findByText('You already have a report running. Please wait for it to finish.'),
    ).toBeInTheDocument()
  })

  it('shows the failure message and retries', async () => {
    let calls = 0
    server.use(
      http.post('/api/reports/ticker', () => {
        calls++
        return HttpResponse.json({ id: 't1', kind: 'ticker', status: 'queued' }, { status: 202 })
      }),
      http.get('/api/jobs/t1', () =>
        calls < 2
          ? job('failed', { message: 'Agent unavailable' })
          : job('completed', { report: { markdown: 'recovered' } }),
      ),
    )
    renderPage()
    await submit()
    expect(await screen.findByText('Agent unavailable')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('recovered')).toBeInTheDocument()
    expect(calls).toBe(2)
  })

  it('signs the user out on a 401', async () => {
    server.use(
      http.post('/api/reports/ticker', () =>
        HttpResponse.json({ error: { code: 'unauthorized', message: 'no' } }, { status: 401 }),
      ),
    )
    renderPage()
    await waitFor(() => expect(screen.getByTestId('auth')).toHaveTextContent('signedIn'))
    await submit()
    await waitFor(() => expect(screen.getByTestId('auth')).toHaveTextContent('signedOut'))
  })
})
