import { describe, expect, it } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from '../test/server'
import App from '../App'

const plan = { buy_date: '2026-12-07', review_date: '2027-01-04', stop: 90, exit_reasons: ['close at or below the stop of 90.00'] }
const buy = {
  ticker: 'UP', status: 'researched', skip_reason: null, action: 'Buy', score: 2.5, reason: 'up 60.0%', weight: 0.2,
  stop_loss: 90, stop_distance: 0.1, screen_rank: 1, sector: 'Energy', plan,
  bull_case: null, bear_case: null, citations: [], data: { news: { status: 'not_used' } },
}

function setup(mode = 'momentum', names: unknown[] = [buy], unsupported: string[] = []) {
  const sent: unknown[] = []
  const job = { id: 'm', kind: 'weekly', status: 'completed', report: { markdown: 'Body text' } }
  server.use(
    http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
    http.post('/api/reports/weekly', async ({ request }) => {
      sent.push(await request.json())
      return HttpResponse.json(job)
    }),
    http.get('/api/jobs/m', () => HttpResponse.json(job)),
    http.get('/api/reports/m/decisions', () =>
      HttpResponse.json({ available: true, as_of: '2026-11-30', mode, weekly: true, names, excluded: [], unsupported, changes: null }),
    ),
  )
  render(
    <MemoryRouter initialEntries={['/weekly']}>
      <App />
    </MemoryRouter>,
  )
  return sent
}

describe('momentum', () => {
  it('lists the strategies, with the unbuilt ones unavailable', async () => {
    setup()
    const strategy = await screen.findByLabelText('Strategy')
    const options = within(strategy).getAllByRole<HTMLOptionElement>('option')
    expect(options.map((o) => [o.textContent, o.disabled])).toEqual([
      ['Balanced', false],
      ['Momentum', false],
      ['Earnings-yield screen', false],
      ['Short-term value (not available yet)', true],
    ])
    expect(screen.getByLabelText('Agent team')).toBeInTheDocument()
  })

  it('asks for momentum without a team and shows plans and the warning', async () => {
    const sent = setup()
    await userEvent.click(await screen.findByLabelText('Agent team'))
    await userEvent.selectOptions(screen.getByLabelText('Strategy'), 'momentum')
    expect(screen.queryByLabelText('Agent team')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /momentum top 10/ }))
    const ranked = await screen.findByRole('region', { name: 'Ranked results' })
    expect(sent).toEqual([{ shortlist: 10, team: false, mode: 'momentum' }])
    expect(within(ranked).getByRole('note')).toHaveTextContent('Backtest passed, but the evidence is modest')
    const table = within(ranked).getByRole('table', { name: 'Buy' })
    expect(within(table).getByRole('columnheader', { name: 'Momentum rank' })).toBeInTheDocument()
    expect(within(table).queryByRole('columnheader', { name: 'Target' })).not.toBeInTheDocument()
    expect(within(table).queryByText('News not used')).not.toBeInTheDocument()
    expect(within(ranked).queryByRole('heading', { name: 'Hold' })).not.toBeInTheDocument()
    expect(within(ranked).queryByRole('heading', { name: 'Sell' })).not.toBeInTheDocument()
    const plans = within(ranked).getByRole('table', { name: 'Buy plans' })
    expect(plans).toHaveTextContent('2026-12-07')
    expect(plans).toHaveTextContent('close at or below the stop of 90.00')
  })

  it('asks for the earnings-yield screen and shows its stop-loss and plan, and the REITs left out', async () => {
    const value = {
      ...buy, ticker: 'VAL', stop_loss: 75, stop_distance: 0.25, low_evidence: null,
      plan: { ...plan, review_date: '2027-03-08', stop: 75, exit_reasons: ['review on 2027-03-08'] },
    }
    const sent = setup('long_term_value', [value], ['SPG', 'O'])
    await userEvent.selectOptions(await screen.findByLabelText('Strategy'), 'long_term_value')
    expect(screen.queryByLabelText('Agent team')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /earnings-yield screen top 10/ }))
    const ranked = await screen.findByRole('region', { name: 'Ranked results' })
    expect(sent).toEqual([{ shortlist: 10, team: false, mode: 'long_term_value' }])
    expect(within(ranked).getByRole('note')).toHaveTextContent('the earnings-yield screen failed its backtest')
    const table = within(ranked).getByRole('table', { name: 'Buy' })
    expect(within(table).getByRole('columnheader', { name: 'Value rank' })).toBeInTheDocument()
    expect(within(table).getByRole('columnheader', { name: 'Stop-loss' })).toBeInTheDocument()
    expect(within(table).getByRole('cell', { name: '75.00' })).toBeInTheDocument()
    expect(within(ranked).getByRole('table', { name: 'Buy plans' })).toHaveTextContent('2027-03-08')
    expect(within(ranked).getByText('SPG, O')).toBeInTheDocument()
    expect(within(ranked).getByText(/volatility-based/)).toBeInTheDocument()
  })

  it('says when a momentum week has nothing to buy, with no other groups', async () => {
    setup('momentum', [])
    await userEvent.selectOptions(await screen.findByLabelText('Strategy'), 'momentum')
    await userEvent.click(screen.getByRole('button', { name: /momentum top 10/ }))
    const ranked = await screen.findByRole('region', { name: 'Ranked results' })
    expect(within(ranked).getByText('No Buy candidates this week.')).toBeInTheDocument()
    expect(within(ranked).queryByRole('heading', { name: /Hold|Sell/ })).not.toBeInTheDocument()
  })
})
