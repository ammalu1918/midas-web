import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from '../../test/server'
import App from '../../App'

const overview = (change: number) => ({
  configured: true,
  as_of: '2026-12-07T15:00:00+00:00',
  indices: [{ name: 'S&P 500', symbol: 'SPY', price: 505, change: change * 5, change_pct: change }],
  gainers: [{ symbol: 'BIG', price: 130, change_pct: 30 }],
  losers: [],
  stale: false,
})

function setup(...responses: object[]) {
  let calls = 0
  server.use(
    http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
    http.get('/api/market', () => HttpResponse.json(responses[Math.min(calls++, responses.length - 1)])),
  )
  render(
    <MemoryRouter initialEntries={['/market']}>
      <App />
    </MemoryRouter>,
  )
}

afterEach(() => vi.useRealTimers())

describe('market', () => {
  it('shows the index bar and the movers, and refreshes after 15 minutes', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    setup(overview(1), overview(-2))
    const bar = await screen.findByRole('region', { name: 'Market indices' })
    expect(bar).toHaveTextContent('S&P 500 +5.00 (+1.00%) SPY $505.00')
    const gainers = screen.getByRole('table', { name: 'Daily gainers' })
    expect(within(gainers).getByRole('link', { name: 'BIG' })).toHaveAttribute('href', '/stocks/BIG')
    expect(screen.getByText('No stock qualifies yet.')).toBeInTheDocument()
    await act(() => vi.advanceTimersByTimeAsync(15 * 60 * 1000))
    expect(await within(bar).findByText('-10.00 (-2.00%)')).toBeInTheDocument()
  })

  it('says when the prices are the closing ones', async () => {
    setup({ ...overview(1), closed: true })
    const bar = await screen.findByRole('region', { name: 'Market indices' })
    expect(bar).toHaveTextContent('at close Dec 7')
  })

  it('says when there is no data', async () => {
    setup({ ...overview(0), as_of: null, indices: [], gainers: [], stale: true })
    expect(await screen.findByText(/not available right now/)).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Market indices' })).not.toBeInTheDocument()
  })
})
