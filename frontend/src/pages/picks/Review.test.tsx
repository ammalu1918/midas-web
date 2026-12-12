import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from '../../test/server'
import App from '../../App'

const item = (text: string) => screen.getByText((_, el) => el?.tagName === 'LI' && !!el.textContent?.includes(text))

describe('weekly review', () => {
  it('shows alerts, changes, a card with its plan label, holdings and a short-history scorecard', async () => {
    server.use(
      http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
      http.get('/api/momentum-week', () =>
        HttpResponse.json({
          configured: true, problem: null,
          weeks: [{ as_of: '2026-12-04', report_id: 'x', status: 'complete', start: null, end: null, pick_return: 0.02,
            spy_return: 0.01, difference: 0.01, picks: [{ symbol: 'AAA', weight: 1, entry_date: '2026-12-07', return: 0.02 }] }],
        }),
      ),
      http.get('/api/review', () =>
        HttpResponse.json({
          disclosure: 'Research only, not investment advice.',
          as_of: '2026-12-11', validated: false, buys: 1,
          changes: { previous: '2026-12-04', added: [{ symbol: 'AAA', was: null }], dropped: [{ symbol: 'BBB', now: 'Hold', reason: 'fell' }],
            labels: [], scores: [], flags: [] },
          alerts: [{ kind: 'stop', symbol: 'CCC', text: 'CCC is at or below its stop of 9.00.' }],
          cards: [{ symbol: 'AAA', action: 'Buy', score: 2.5, price: 20, price_date: '2026-12-10', sector: 'Tech', reason: 'returned 80%', month: { from: '2026-11-10', to: '2026-12-11', return: -0.079, spy: -0.06 },
            bull: null, bear: null, verified: false, evidence: [],
            plan: { stop: 16, target: null, buy_date: '2026-12-14', review_date: '2027-01-11', exits: ['close below the 200-day average'],
              note: 'A plan from fixed rules, not a forecast.' }, flags: ['not validated'] }],
          holdings: { total: 1000, concentration: ['AAA is 80% of what is held outside the index fund.'],
            sectors: [{ sector: 'Tech', value: 800, share: 0.8 }],
            rows: [{ symbol: 'ZZZ', value: 200, price: 10, covered: false, label: null, score: null, stop: null, review_date: null, flags: [], share: 0.2 }] },
        }),
      ),
    )
    render(
      <MemoryRouter initialEntries={['/review']}>
        <App />
      </MemoryRouter>,
    )
    expect(await screen.findByText(/CCC is at or below its stop/)).toBeInTheDocument()
    expect(item('AAA is new on the Buy list')).toBeInTheDocument()
    expect(item('BBB left the Buy list')).toBeInTheDocument()
    expect(screen.getByText('A plan from fixed rules, not a forecast.')).toBeInTheDocument()
    expect(screen.getByText('close below the 200-day average')).toBeInTheDocument()
    expect(screen.getByText(/Flags: not validated/)).toBeInTheDocument()
    expect(screen.getByText('Not covered')).toBeInTheDocument()
    expect(screen.getByText(/AAA is 80% of what is held/)).toBeInTheDocument()
    expect(await screen.findByText(/Too few weeks to conclude anything/)).toBeInTheDocument()
    expect(screen.getByText(/not investment advice/)).toBeInTheDocument()
    expect(screen.getByText(/it lagged SPY/)).toBeInTheDocument()
    expect(screen.getByText(/The latest month is left out on purpose/)).toBeInTheDocument()
  })
})
