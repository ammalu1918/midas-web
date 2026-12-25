import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from '../../test/server'
import App from '../../App'

const plan = {
  rule: 'gap fade', ticker: 'AAA', valid_from: '2026-12-10T09:45:00', valid_until: '2026-12-10T10:00:00',
  entry_low: 99.9, entry_high: 100.1, stop: 98, target: 103, time_exit: '2026-12-10T15:55:00', shares: 19,
  blocked: null, status: 'open', return: -0.001, last: 101,
}

describe('day plan', () => {
  it('shows the warning and the plans, and the stop switch hides them', async () => {
    server.use(
      http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
      http.get('/api/paper/auto', () => HttpResponse.json({ trades: [] })),
      http.get('/api/day-plan', () =>
        HttpResponse.json({
          day: '2026-12-10', as_of: '2026-12-10T09:49:00', names: 100, missing: 0,
          limits: { account: 10000, risk_per_trade: 50, daily_loss_limit: 200 },
          watchlist: [], plans: [plan, { ...plan, ticker: 'BBB', blocked: 'daily loss limit' }],
        }),
      ),
    )
    render(
      <MemoryRouter initialEntries={['/day-plan']}>
        <App />
      </MemoryRouter>,
    )
    const table = await screen.findByRole('table', { name: 'Plans' })
    expect(table).toHaveTextContent('AAA')
    expect(table).not.toHaveTextContent('BBB')
    expect(table).toHaveTextContent('outside the entry')
    expect(screen.getByText(/Not validated/)).toBeInTheDocument()
    expect(screen.getByText(/1 more signals were over a limit/)).toBeInTheDocument()
    await userEvent.click(screen.getByLabelText('Stop new plans'))
    expect(screen.queryByRole('table', { name: 'Plans' })).not.toBeInTheDocument()
    window.localStorage.clear()
  })

  it('shows the log of plans and outcomes when it is opened', async () => {
    server.use(
      http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
      http.get('/api/paper/auto', () => HttpResponse.json({ trades: [] })),
      http.get('/api/day-plan', () =>
        HttpResponse.json({
          day: '2026-12-10', as_of: '2026-12-10T09:49:00', names: 100, missing: 0,
          limits: { account: 10000, risk_per_trade: 50, daily_loss_limit: 200 }, watchlist: [], plans: [plan],
        }),
      ),
      http.get('/api/day-plan/log', ({ request }) => {
        expect(new URL(request.url).searchParams.get('day')).toBe('2026-12-10')
        return HttpResponse.json({
          day: '2026-12-10',
          entries: [
            { logged_at: '2026-12-10T14:50:00+00:00', ticker: 'AAA', rule: 'gap fade', status: 'waiting', return: null, plan_time: '2026-12-10T14:49:00+00:00', first_bar_after: '2026-12-10T14:45:00+00:00' },
            { logged_at: '2026-12-10T15:20:00+00:00', ticker: 'AAA', rule: 'gap fade', status: 'target', return: 0.03, plan_time: '2026-12-10T15:19:00+00:00', first_bar_after: '2026-12-10T14:45:00+00:00' },
          ],
        })
      }),
    )
    render(
      <MemoryRouter initialEntries={['/day-plan']}>
        <App />
      </MemoryRouter>,
    )
    await userEvent.click(await screen.findByRole('tab', { name: 'Log' }))
    const log = await screen.findByRole('table', { name: 'Plan log' })
    expect(log).toHaveTextContent('waiting')
    expect(log).toHaveTextContent('target')
    expect(log).toHaveTextContent('3.00%')
    window.localStorage.clear()
  })

  it('adds a plan of today to the portfolio with its stop and target', async () => {
    const day = new Date().toLocaleDateString('en-CA', { timeZone: 'America/New_York' })
    const sent: unknown[] = []
    server.use(
      http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
      http.get('/api/paper/auto', () => HttpResponse.json({ trades: [] })),
      http.get('/api/day-plan', () =>
        HttpResponse.json({
          day, as_of: `${day}T09:49:00`, names: 100, missing: 0,
          limits: { account: 10000, risk_per_trade: 50, daily_loss_limit: 200 },
          watchlist: [], plans: [plan],
        }),
      ),
      http.get('/api/paper/quote/AAA', () => HttpResponse.json({ price: 100.5 })),
      http.get('/api/paper', () => HttpResponse.json({ holdings: [] })),
      http.post('/api/paper/entries', async ({ request }) => {
        sent.push(await request.json())
        return new HttpResponse(null, { status: 204 })
      }),
      http.put('/api/paper/levels/AAA', async ({ request }) => {
        sent.push(await request.json())
        return new HttpResponse(null, { status: 204 })
      }),
    )
    render(
      <MemoryRouter initialEntries={['/day-plan']}>
        <App />
      </MemoryRouter>,
    )
    await userEvent.click(await screen.findByRole('button', { name: 'Add AAA to portfolio' }))
    expect(await screen.findByText('Bought 19 at $100.50. Stop and target saved.')).toBeInTheDocument()
    expect(sent).toEqual([
      { kind: 'buy', day, symbol: 'AAA', quantity: 19, price: 100.5 },
      { stop: 98, target: 103 },
    ])
  })

  it('switches auto trade on for a plan still open, and off again', async () => {
    const day = new Date().toLocaleDateString('en-CA', { timeZone: 'America/New_York' })
    const open = { ...plan, status: 'waiting', return: null, valid_until: `${day}T23:59` }
    let trades: unknown[] = []
    const sent: unknown[] = []
    server.use(
      http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
      http.get('/api/day-plan', () =>
        HttpResponse.json({
          day, as_of: null, names: 100, missing: 0,
          limits: { account: 10000, risk_per_trade: 50, daily_loss_limit: 200 },
          watchlist: [], plans: [open],
        }),
      ),
      http.get('/api/paper/auto', () => HttpResponse.json({ trades })),
      http.post('/api/paper/auto', async ({ request }) => {
        sent.push(await request.json())
        trades = [{ id: 7, symbol: 'AAA', day, rule: 'gap fade', status: 'waiting', note: '' }]
        return new HttpResponse(null, { status: 204 })
      }),
      http.delete('/api/paper/auto/7', () => {
        trades = [{ id: 7, symbol: 'AAA', day, rule: 'gap fade', status: 'cancelled', note: 'Turned off' }]
        return new HttpResponse(null, { status: 204 })
      }),
    )
    render(
      <MemoryRouter initialEntries={['/day-plan']}>
        <App />
      </MemoryRouter>,
    )
    await userEvent.click(await screen.findByRole('button', { name: 'Auto trade AAA' }))
    await userEvent.click(screen.getByRole('tab', { name: 'Trades' }))
    expect(await screen.findByRole('table', { name: 'Auto trades' })).toHaveTextContent('Waiting to buy')
    expect(sent).toEqual([expect.objectContaining({ ticker: 'AAA', day, shares: 19, stop: 98 })])
    await userEvent.click(screen.getByRole('button', { name: 'Turn off AAA' }))
    await userEvent.click(screen.getByRole('tab', { name: 'Plans' }))
    expect(await screen.findByRole('button', { name: 'Auto trade AAA' })).toBeInTheDocument()
  })
})
