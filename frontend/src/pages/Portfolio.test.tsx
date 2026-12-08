import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from '../test/server'
import App from '../App'

const base = { configured: true, problem: null, start_value: 10000, trial_weeks: 26 }

function setup(body: object) {
  server.use(
    http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
    http.get('/api/portfolio', () => HttpResponse.json({ ...base, ...body })),
  )
  render(
    <MemoryRouter initialEntries={['/portfolio']}>
      <App />
    </MemoryRouter>,
  )
}

describe('paper portfolio', () => {
  it('compares with SPY and shows what is held and sold', async () => {
    setup({
      status: 'ok', start: '2026-12-07', end: '2026-12-18', weeks: 1, value: 10100, spy_value: 9900,
      worst_fall: 0.02, spy_worst_fall: 0.03, cash: 1000,
      holdings: [{ symbol: 'AAA', bought: '2026-12-07', value: 1100, return: 0.1, price: 110, stop: 80, selling: 'trailing stop' }],
      trades: [{ symbol: 'BBB', bought: '2026-12-07', sold: '2026-12-10', return: -0.2, reason: 'trailing stop' }],
    })
    expect(await screen.findByText('$10,100.00')).toBeInTheDocument()
    expect(screen.getByText('$9,900.00')).toBeInTheDocument()
    expect(screen.getByRole('table', { name: 'Holdings' })).toHaveTextContent('Sell at the next close: trailing stop')
    expect(screen.getByRole('table', { name: 'Past trades' })).toHaveTextContent('-20.00%')
  })

  it('shows no total when something is missing', async () => {
    setup({ status: 'incomplete' })
    expect(await screen.findByRole('note')).toHaveTextContent('no total is shown')
  })
})
