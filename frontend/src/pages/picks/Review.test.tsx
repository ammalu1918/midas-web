import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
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
      http.get('/api/monthly-outlook', () =>
        HttpResponse.json({
          configured: true, label: 'Outlook, not a forecast.',
          outlooks: { AAA: { as_of: '2026-12-10', method: 'empirical', band: { p5: -0.2, p16: -0.1, p84: 0.12, p95: 0.2 }, volatility: {},
            base: { months: 36, from: '2023-12-01', to: '2026-12-10', up: 0.58, mean: 0.01, median: 0.012, typical_drawdown: -0.05, worst_drawdown: -0.3, worst_month: -0.25 },
            flags: ['fat tails'], label: 'Outlook, not a forecast.' } },
          calibration: { months: 0, share68: null, share90: null, names: {}, needed: 30, probabilities: false,
            note: 'Probability statements are shown only once the stated ranges have held up.' },
        }),
      ),
      http.get('/api/monthly-outlook/scenarios', () => HttpResponse.json({ scenarios: {} })),
      http.post('/api/monthly-outlook/AAA/scenarios', () => {
        const c = { driver: 'Momentum keeps working, E1.', evidence: ['E1'], catalysts: ['CPI release 2027-01-13'], confirms: ['stays in range'], invalidates: ['a close below the stop'] }
        return HttpResponse.json({ symbol: 'AAA', as_of: '2026-12-10', unstable: true, written: true,
          body: { scenarios: { bull: c, base: c, bear: c, assumptions: [], data_gaps: ['no earnings date'] },
            inputs: { evidence: [{ id: 'E1', text: 'Screen: returned 80%' }], catalysts: [] }, passed: 2, runs: 3 } })
      }),
      http.get('/api/prediction', () =>
        HttpResponse.json({
          as_of: '2026-12-11', made: '2026-12-12', validated: false,
          label: 'Not validated: this model failed its test. Research only, not a forecast.',
          picks: [{ rank: 1, ticker: 'PPP', score: 0.1, stop_pct: 0.09, price: 50, buy_at: 50, sell_at: 58, stop_at: 45.5 }],
          rules: { buy: 'the first session after the signal Friday', stop: 'sell after a close at or below the stop', time: 'sell after 8 weeks at the latest' },
          study: { result: 'not passed', cohorts: 35, needed_t: 2.24, t_28_days: 0.7, t_timing_rules: 1.31 },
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
          holdings: { total: 1000, stop_risk: { amount: 30, share: 0.03, limit: 0.05, missing: ['ZZZ'] }, concentration: ['AAA is 80% of what is held outside the index fund.'],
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
    expect(screen.getByText((_, el) => el?.tagName === 'SUMMARY' && /last month -7.90% \(SPY -6.00%\)/.test(el.textContent ?? ''))).toBeInTheDocument()
    expect(item('BBB left the Buy list')).toBeInTheDocument()
    expect(screen.getByText('A plan from fixed rules, not a forecast.')).toBeInTheDocument()
    expect(screen.getByText('close below the 200-day average')).toBeInTheDocument()
    expect(screen.getByText(/Flags: not validated/)).toBeInTheDocument()
    expect(screen.getByText('Not covered')).toBeInTheDocument()
    expect(screen.getByText(/AAA is 80% of what is held/)).toBeInTheDocument()
    expect(await screen.findByText(/Too few weeks to conclude anything/)).toBeInTheDocument()
    expect(screen.getByText(/sold at its own stop you lose/)).toHaveTextContent('$30.00, 3.00% of what you hold (limit 5.00%). ZZZ has no stop')
    expect(screen.getByText(/Against just buying SPY/)).toHaveTextContent('Too few weeks to call this an edge or a miss')
    expect(screen.getByText(/not investment advice/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('tab', { name: /Buy list/ }))
    expect(await screen.findByText(/Monthly outlook \(outlook, not a forecast\)/)).toBeInTheDocument()
    expect(screen.getByText(/Base rates over 36 months/)).toBeInTheDocument()
    expect(screen.getByRole('img', { name: /68% of past months fell between -10.00% and \+12.00%/ })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('tab', { name: 'Track record' }))
    expect(screen.getByText(/Too few scored months to judge the ranges: 30 are needed first/)).toBeInTheDocument()
    expect(screen.getByText(/No probability statements are shown/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('tab', { name: 'Next month' }))
    expect(await screen.findByText(/Not validated: this model failed its test/)).toBeInTheDocument()
    expect(screen.getByText(/t-statistic of 0.7 \(sell after 28 days\) and 1.31/)).toBeInTheDocument()
    expect(screen.getByText('$45.50')).toBeInTheDocument()
    expect(screen.getByText(/Buy: the first session after the signal Friday/)).toBeInTheDocument()
    expect(screen.getByText(/No scenarios written yet/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('tab', { name: /Buy list/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Write scenarios' }))
    expect((await screen.findAllByText(/Momentum keeps working, E1\./)).length).toBe(3)
    expect(screen.getAllByText(/Unstable: the repeated runs relied on different evidence/)).toHaveLength(1)
    expect(screen.getByText(/2 of 3 runs passed/)).toBeInTheDocument()
    expect(screen.getByText('E1: Screen: returned 80%')).toBeInTheDocument()
    for (const phrase of ['predicted price', 'price target', 'will rise', 'guaranteed']) {
      expect(document.body.textContent?.toLowerCase()).not.toContain(phrase)
    }
    expect(screen.getByText(/it lagged SPY/)).toBeInTheDocument()
    expect(screen.getByText(/The latest month is left out on purpose/)).toBeInTheDocument()
  })
})
