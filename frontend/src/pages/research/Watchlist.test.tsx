import { afterEach, describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from '../../test/server'
import App from '../../App'

const watched = (symbol: string, id?: string) => ({
  symbol,
  latest: id ? { id, completed_at: '2026-12-02T10:00:00+00:00' } : null,
})
const listing = (...symbols: object[]) => ({ symbols, limit: 20 })

function setup(...symbols: object[]) {
  const posts: string[] = []
  server.events.on('request:start', ({ request }) => {
    if (request.method === 'POST') posts.push(new URL(request.url).pathname)
  })
  server.use(
    http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
    http.get('/api/watchlist', () => HttpResponse.json(listing(...symbols))),
    http.get('/api/reports/r1', () => HttpResponse.json({ id: 'r1', symbol: 'AAPL', markdown: 'Saved body' })),
  )
  render(
    <MemoryRouter initialEntries={['/watchlist']}>
      <App />
    </MemoryRouter>,
  )
  return posts
}

afterEach(() => server.events.removeAllListeners())

describe('watchlist', () => {
  it('opens the latest saved report without starting one', async () => {
    const posts = setup(watched('AAPL', 'r1'), watched('MSFT'))
    await userEvent.click(await screen.findByRole('button', { name: 'Open AAPL report' }))
    expect(await screen.findByText('Saved body')).toBeInTheDocument()
    expect(screen.getByText('No report yet')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Open MSFT report' })).not.toBeInTheDocument()
    expect(posts).toEqual([])
  })

  it('shows prices and analyzes a symbol where it is', async () => {
    server.use(
      http.get('/api/watchlist/quotes', () =>
        HttpResponse.json({ quotes: { AAPL: { price: 210.5, change_pct: -1.25 } } }),
      ),
      http.post('/api/reports/ticker', () =>
        HttpResponse.json({ id: 't1', kind: 'ticker', status: 'completed', report: { markdown: 'Fresh body' } }, { status: 202 }),
      ),
    )
    setup(watched('AAPL'), watched('MSFT'))
    expect(await screen.findByText('-1.25%')).toHaveClass('down')
    expect(screen.getByText('$210.50')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Analyze AAPL' }))
    expect(await screen.findByText('Fresh body')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'AAPL analysis' })).toBeInTheDocument()
  })

  it('adds and removes symbols', async () => {
    server.use(
      http.post('/api/watchlist', async ({ request }) => {
        expect(await request.json()).toEqual({ symbol: 'AAPL' })
        return HttpResponse.json(listing(watched('AAPL')))
      }),
      http.delete('/api/watchlist/AAPL', () => new HttpResponse(null, { status: 204 })),
    )
    setup()
    await screen.findByText('Symbols you add will appear here.')
    await userEvent.type(screen.getByLabelText('Add a symbol'), 'aapl')
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Remove AAPL' }))
    expect(await screen.findByText('Symbols you add will appear here.')).toBeInTheDocument()
  })

  it('rejects an invalid symbol before sending and shows a full list error', async () => {
    const posts = setup()
    await screen.findByText('Symbols you add will appear here.')
    const box = screen.getByLabelText('Add a symbol')
    await userEvent.type(box, '<b>')
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))
    expect(screen.getByRole('alert')).toHaveTextContent('valid ticker')
    expect(posts).toEqual([])
    server.use(
      http.post('/api/watchlist', () =>
        HttpResponse.json({ error: { code: 'WATCHLIST_FULL', message: 'A watchlist holds at most 20 symbols.' } }, { status: 409 }),
      ),
    )
    await userEvent.clear(box)
    await userEvent.type(box, 'zzz')
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))
    expect(await screen.findByText('A watchlist holds at most 20 symbols.')).toBeInTheDocument()
  })
})
