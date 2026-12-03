import { describe, expect, it } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { server } from '../test/server'
import { AuthProvider, useAuth } from '../auth/AuthContext'
import Ticker from './Ticker'

const INVALID = 'Enter a valid ticker symbol, e.g. AAPL or BRK.B'

function Probe() {
  const { state } = useAuth()
  return <div data-testid="auth">{state.status}</div>
}

function renderPage() {
  server.use(http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })))
  return render(
    <AuthProvider>
      <Probe />
      <Ticker pollMs={10} />
    </AuthProvider>,
  )
}

const received: unknown[] = []

const start = (status = 'queued') =>
  http.post('/api/reports/ticker', async ({ request }) => {
    received.push(await request.json())
    return HttpResponse.json({ id: 't1', kind: 'ticker', status }, { status: 202 })
  })

const job = (status: string, extra: object = {}) =>
  HttpResponse.json({ id: 't1', kind: 'ticker', status, ...extra })

async function submit(text: string) {
  const input = screen.getByLabelText('Ticker symbol')
  await userEvent.clear(input)
  if (text) await userEvent.type(input, text)
  await userEvent.click(screen.getByRole('button', { name: 'Get report' }))
}

describe('Ticker page', () => {
  it.each(['', '   ', 'TOOLONGSYM', 'ABCDEFGHI', 'AA PL', 'AAPL1', 'A.B.C', '.A', 'A.'])(
    'rejects %j client-side without any request',
    async (text) => {
      received.length = 0
      server.use(start())
      renderPage()
      await submit(text)
      expect(await screen.findByText(INVALID)).toBeInTheDocument()
      expect(received).toHaveLength(0)
    },
  )

  it.each([['ABCDEFGH', 'ABCDEFGH'], ['brk.b', 'BRK.B']])(
    'accepts %j and sends %j',
    async (text, sent) => {
      received.length = 0
      server.use(start())
      renderPage()
      await submit(text)
      await waitFor(() => expect(received).toHaveLength(1))
      expect(JSON.stringify(received[0])).toContain(sent)
    },
  )

  it('sends the uppercase ticker, shows progress, then the report', async () => {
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
    await submit(' aapl ')
    expect(await screen.findByText('Queued…')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Get report' })).toBeDisabled()
    expect(await screen.findByRole('heading', { name: 'AAPL report' })).toBeInTheDocument()
    expect(received).toEqual([{ ticker: 'AAPL' }])
    expect(screen.queryByText(INVALID)).not.toBeInTheDocument()
  })

  it('accepts a class-share ticker like brk.b', async () => {
    received.length = 0
    server.use(start('completed'), http.get('/api/jobs/t1', () => job('completed', { report: { markdown: 'ok' } })))
    renderPage()
    await submit('brk.b')
    await screen.findByText('ok')
    expect(received).toEqual([{ ticker: 'BRK.B' }])
  })

  it('shows the researching message when running', async () => {
    server.use(start(), http.get('/api/jobs/t1', () => job('running')))
    renderPage()
    await submit('AAPL')
    expect(await screen.findByText('Researching, this can take a few minutes…')).toBeInTheDocument()
  })

  it('shows the backend message for a rejected ticker', async () => {
    server.use(
      start(),
      http.get('/api/jobs/t1', () => job('rejected', { message: 'That ticker is not covered.' })),
    )
    renderPage()
    await submit('ZZZZ')
    expect(await screen.findByText('That ticker is not covered.')).toBeInTheDocument()
  })

  it('shows a friendly message on 429 TOO_MANY_JOBS', async () => {
    server.use(
      http.post('/api/reports/ticker', () =>
        HttpResponse.json({ error: { code: 'TOO_MANY_JOBS', message: 'busy' } }, { status: 429 }),
      ),
    )
    renderPage()
    await submit('AAPL')
    expect(
      await screen.findByText('You already have a report running. Please wait for it to finish.'),
    ).toBeInTheDocument()
  })

  it('shows the inline invalid message on a server VALIDATION_ERROR', async () => {
    server.use(
      http.post('/api/reports/ticker', () =>
        HttpResponse.json({ error: { code: 'VALIDATION_ERROR', message: 'bad' } }, { status: 422 }),
      ),
    )
    renderPage()
    await submit('AAPL')
    expect(await screen.findByText(INVALID)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Get report' })).toBeEnabled()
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
    await submit('AAPL')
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
    await submit('AAPL')
    await waitFor(() => expect(screen.getByTestId('auth')).toHaveTextContent('signedOut'))
  })
})
