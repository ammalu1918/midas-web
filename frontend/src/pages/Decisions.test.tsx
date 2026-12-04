import { describe, expect, it } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from '../test/server'
import App from '../App'

const name = (ticker: string, extra: object = {}) => ({
  ticker, status: 'researched', skip_reason: null, action: 'Hold', score: 0.1, reason: `why ${ticker}`,
  bull_case: `bull ${ticker}`, bear_case: `bear ${ticker}`,
  citations: [{ source_id: 's1', metric: 'revenue', value: 1234.5, period_date: '2026-09-30', available_at: '2026-10-30' }],
  data: { news: { status: 'used' } }, ...extra,
})

const report = {
  id: 'w', kind: 'weekly', shortlist: 10, team: false, symbol: null, as_of: '2026-11-30',
  completed_at: '2026-11-30T10:00:00+00:00', picks: [], deletable: false,
}

const decisions = {
  available: true,
  as_of: '2026-11-30',
  names: [
    name('TOP', { action: 'Buy', score: 0.8 }),
    name('QUIET', { data: { news: { status: 'none' } } }),
    name('GONE', { status: 'skipped', skip_reason: 'research failed', action: null, score: null, data: { news: { status: 'unknown' } } }),
  ],
  changes: {
    status: 'compared', report_id: 'v', as_of: '2026-11-23', new: ['QUIET'], dropped: ['OLD'],
    actions: [{ ticker: 'TOP', from: 'Hold', to: 'Buy', score_from: 0.2, score_to: 0.8 }], moves: [],
  },
}

function setup(path: string, answer: object = decisions) {
  server.use(
    http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
    http.get('/api/reports', () => HttpResponse.json({ reports: [report] })),
    http.get('/api/reports/w', () => HttpResponse.json({ ...report, markdown: 'Body text' })),
    http.get('/api/reports/w/decisions', () => HttpResponse.json(answer)),
    http.get('/api/stocks/TOP', () =>
      HttpResponse.json({
        symbol: 'TOP',
        entries: [
          { report_id: 'w', kind: 'weekly', as_of: '2026-11-30', completed_at: report.completed_at, shortlist: 10, team: false, status: 'researched', skip_reason: null, action: 'Buy', score: 0.8, news: 'used' },
          { report_id: 'v', kind: 'ticker', as_of: '2026-11-23', completed_at: report.completed_at, shortlist: null, team: false, status: 'researched', skip_reason: null, action: 'Hold', score: 0.2, news: 'not_used' },
        ],
        latest: { as_of: '2026-11-30', report_id: 'w', name: name('TOP') },
      }),
    ),
  )
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

const open = async () => userEvent.click(await screen.findByRole('button', { name: /^Open Weekly top 10/ }))

describe('decision view', () => {
  it('ranks names, shows data gaps and lists changes', async () => {
    setup('/history')
    await open()
    const ranked = await screen.findByRole('region', { name: 'Ranked results' })
    const rows = within(ranked).getAllByRole('row').slice(1)
    expect(rows.map((r) => within(r).getByRole('link').textContent)).toEqual(['TOP', 'QUIET', 'GONE'])
    expect(within(rows[0]).queryByText(/news/i)).not.toBeInTheDocument()
    expect(within(rows[1]).getByText('No news found')).toBeInTheDocument()
    expect(within(rows[2]).getByText('Skipped')).toBeInTheDocument()
    expect(within(rows[2]).getByText('research failed')).toBeInTheDocument()
    expect(within(ranked).getByText('Dropped names').nextElementSibling).toHaveTextContent('OLD')
    expect(within(ranked).getByText('Action changes').nextElementSibling).toHaveTextContent('TOP: Hold to Buy (score 0.20 to 0.80)')
    expect(screen.getByText('Body text')).toBeInTheDocument()
  })

  it('says when there is nothing to compare with', async () => {
    setup('/history', { ...decisions, changes: { status: 'no_earlier_week' } })
    await open()
    expect(await screen.findByText(/nothing to compare with/)).toBeInTheDocument()
  })

  it('shows an older report as text and says ranked results are not available', async () => {
    setup('/history', { available: false })
    await open()
    expect(await screen.findByText('Ranked results are not available for this report.')).toBeInTheDocument()
    expect(screen.getByText('Body text')).toBeInTheDocument()
  })

  it('opens a stock page with its history, cases and cited figures', async () => {
    setup('/history')
    await open()
    await userEvent.click(within(await screen.findByRole('table')).getByRole('link', { name: 'TOP' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'TOP' })).toBeInTheDocument()
    expect(await screen.findByText('bull TOP')).toBeInTheDocument()
    expect(screen.getByText('bear TOP')).toBeInTheDocument()
    expect(screen.getByRole('rowheader', { name: 'revenue' })).toBeInTheDocument()
    const dates = screen.getAllByRole('rowheader', { name: /2026-/ }).map((c) => c.textContent)
    expect(dates).toEqual(['2026-11-30', '2026-11-23'])
    expect(screen.getByRole('link', { name: 'Analyze TOP' })).toHaveAttribute('href', '/ticker?symbol=TOP')
  })
})
