import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from '../test/server'
import App from '../App'

const plan = {
  rule: 'gap fade', ticker: 'AAA', valid_from: '2026-12-10T09:45:00', valid_until: '2026-12-10T10:00:00',
  entry_low: 99.9, entry_high: 100.1, stop: 98, target: 103, time_exit: '2026-12-10T15:55:00', shares: 19,
  blocked: null, status: 'open', return: -0.001, last: 101,
}

describe('day plan', () => {
  it('shows the warning and the plans, and the stop switch hides them', async () => {
    server.use(
      http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
      http.get('/api/day-plan', () =>
        HttpResponse.json({
          day: '2026-12-10', as_of: '2026-12-10T09:49:00', names: 100, missing: 0,
          limits: { account: 10000, risk_per_trade: 50, max_trades: 5, daily_loss_limit: 200 },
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
})
