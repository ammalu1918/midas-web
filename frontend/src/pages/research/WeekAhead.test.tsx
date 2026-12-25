import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from '../../test/server'
import App from '../../App'

describe('week ahead', () => {
  it('shows the week, the calendar and what is at risk', async () => {
    server.use(
      http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
      http.get('/api/outlook', () =>
        HttpResponse.json({
          configured: true,
          events: [{ day: '2027-01-13', name: 'CPI release' }],
          events_short: false,
          market: {
            week_to: '2026-12-11', spy: -1.2, dollar: 0.3, inflation: null,
            yields: { as_of: '2026-12-11', rates: [{ name: '10-year Treasury', value: 4.9, change: -0.1 }] },
            breadth: { up: 300, down: 700 },
            sectors: [{ symbol: 'XLE', name: 'Energy', change: 2 }],
          },
          holdings: [
            { symbol: 'AAA', price: 100, stop: 90, target: null, at_risk: 50, value: 500, headlines: [] },
            { symbol: 'BBB', price: 10, stop: null, target: null, at_risk: null, value: 200, headlines: [] },
          ],
          picks: { as_of: '2026-12-11', symbols: ['CCC'] },
        }),
      ),
    )
    render(
      <MemoryRouter initialEntries={['/week-ahead']}>
        <App />
      </MemoryRouter>,
    )
    expect(await screen.findByText(/300 liquid stocks rose and 700 fell \(30% rose\)/)).toBeInTheDocument()
    expect(screen.getByText('2027-01-13: CPI release')).toBeInTheDocument()
    expect(screen.getByText(/Lost if every stop is hit at its level: \$50.00. \$200.00 is held with no stop/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('tab', { name: 'Your levels' }))
    expect(screen.getByRole('table', { name: 'Levels' })).toHaveTextContent('No stop')
  })
})
