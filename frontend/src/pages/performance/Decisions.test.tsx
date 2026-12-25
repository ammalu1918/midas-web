import { describe, expect, it } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from '../../test/server'
import App from '../../App'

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
  weekly: true,
  excluded: [],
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
    http.get('/api/watchlist', () => HttpResponse.json({ symbols: [{ symbol: 'TOP', latest: null }], limit: 20 })),
    http.get('/api/stocks/TOP', () =>
      HttpResponse.json({
        symbol: 'TOP',
        entries: [
          { report_id: 'w', kind: 'weekly', as_of: '2026-11-30', completed_at: report.completed_at, shortlist: 10, team: false, status: 'researched', skip_reason: null, action: 'Buy', score: 0.8, news: 'used', unconfirmed: 0 },
          { report_id: 'v', kind: 'ticker', as_of: '2026-11-23', completed_at: report.completed_at, shortlist: null, team: false, status: 'researched', skip_reason: null, action: 'Hold', score: 0.2, news: 'not_used', unconfirmed: 0 },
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

/** The name rows of every group, without the header rows. */
const bodyRows = (region: HTMLElement) => within(region).getAllByRole('row').filter((r) => within(r).queryByRole('rowheader'))

const open = async () => userEvent.click(await screen.findByRole('button', { name: /^Open Weekly top 10/ }))

describe('decision view', () => {
  it('groups names by call, shows data gaps and lists changes', async () => {
    setup('/weekly?past=1')
    await open()
    const ranked = await screen.findByRole('region', { name: 'Ranked results' })
    const rows = bodyRows(ranked)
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
    setup('/weekly?past=1', { ...decisions, changes: { status: 'no_earlier_week' } })
    await open()
    expect(await screen.findByText(/nothing to compare with/)).toBeInTheDocument()
  })

  it('shows an older report as text and says ranked results are not available', async () => {
    setup('/weekly?past=1', { available: false })
    await open()
    expect(await screen.findByText('Ranked results are not available for this report.')).toBeInTheDocument()
    expect(screen.getByText('Body text')).toBeInTheDocument()
  })

  it('says when the earlier week has no ranked results, and labels each kind of news gap', async () => {
    setup('/weekly?past=1', {
      ...decisions,
      names: [name('OFF', { data: { news: { status: 'not_used' } } }), name('OLD', { data: { news: { status: 'unknown' } } })],
      changes: { status: 'earlier_week_not_ranked', report_id: 'v', as_of: '2026-11-23' },
    })
    await open()
    expect(await screen.findByText(/as of 2026-11-23 has no ranked results/)).toBeInTheDocument()
    expect(screen.getByText('News not used')).toBeInTheDocument()
    expect(screen.getByText('News status unknown')).toBeInTheDocument()
  })

  it.each([
    ['/weekly', /^Get the weekly/],
    ['/watchlist', 'Analyze TOP'],
  ])('keeps the report on %s after visiting a stock page and going back', async (path, button) => {
    const job = { id: 'w', kind: 'weekly', status: 'completed', report: { markdown: 'Body text' } }
    server.use(
      http.post('/api/reports/:kind', () => HttpResponse.json(job)),
      http.get('/api/jobs/w', () => HttpResponse.json(job)),
    )
    setup(path)
    await userEvent.click(await screen.findByRole('button', { name: button }))
    await userEvent.click(within(await screen.findByRole('table', { name: 'Buy' })).getByRole('link', { name: 'TOP' }))
    await screen.findByRole('heading', { level: 1, name: 'TOP' })
    await userEvent.click(screen.getByRole('link', { name: path === '/watchlist' ? 'Watchlist' : /This week/ }))
    if (path !== '/watchlist') await userEvent.click(await screen.findByRole('tab', { name: 'Reports' }))
    expect(await screen.findByText('Body text')).toBeInTheDocument()
    expect(await screen.findByRole('region', { name: 'Ranked results' })).toBeInTheDocument()
  })

  it('reopens the history report named in the address', async () => {
    setup('/weekly?open=w')
    expect(await screen.findByText('Body text')).toBeInTheDocument()
  })

  it('goes back to an empty page, without an error, when the server no longer has the report', async () => {
    const job = { id: 'w', kind: 'weekly', status: 'completed', report: { markdown: 'Body text' } }
    server.use(http.post('/api/reports/weekly', () => HttpResponse.json(job)))
    setup('/weekly')
    await userEvent.click(await screen.findByRole('button', { name: /^Get the weekly/ }))
    await userEvent.click(within(await screen.findByRole('table', { name: 'Buy' })).getByRole('link', { name: 'TOP' }))
    server.use(
      http.get('/api/jobs/w', () => HttpResponse.json({}, { status: 404 })),
      http.get('/api/review', () =>
        HttpResponse.json({ disclosure: '', as_of: null, validated: null, changes: null, cards: [], buys: 0, alerts: [],
          holdings: { total: 0, concentration: [], stop_risk: null, sectors: [], rows: [] } }),
      ),
    )
    await userEvent.click(screen.getByRole('link', { name: /This week/ }))
    await userEvent.click(await screen.findByRole('tab', { name: 'Reports' }))
    expect(await screen.findByText('Your report will appear here.')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('shows an error for a stock page that cannot be loaded', async () => {
    server.use(http.get('/api/stocks/NOPE', () => HttpResponse.json({ error: { message: 'Invalid ticker symbol.' } }, { status: 422 })))
    setup('/stocks/NOPE')
    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid ticker symbol.')
    expect(screen.queryByRole('link', { name: 'Analyze NOPE' })).not.toBeInTheDocument()
  })

  it('shows the latest close and a month of prices for each name', async () => {
    server.use(
      http.get('/api/stocks/:symbol/prices', ({ params }) =>
        HttpResponse.json({
          configured: true, symbol: params.symbol, stale: false, problem: params.symbol === 'GONE' ? 'rate_limited' : null,
          closes: params.symbol === 'GONE' ? [] : [{ date: '2025-12-05', close: 100 }, { date: '2026-11-30', close: 110 }, { date: '2026-12-04', close: 125 }],
        }),
      ),
    )
    setup('/weekly?past=1')
    await open()
    const card = await screen.findByRole('figure', { name: 'TOP price' })
    expect(await within(card).findByText('$125.00', { selector: 'strong' })).toBeInTheDocument()
    expect(within(card).getByText(/Last close 2026-12-04. \+13.6% since 2026-11-30/)).toBeInTheDocument()
    expect(within(card).getByText('Dashed: report date')).toBeInTheDocument()
    const plot = within(card).getByRole('img', { name: 'TOP closing price from 2026-11-30 to 2026-12-04' })
    plot.focus()
    await userEvent.keyboard('{ArrowLeft}')
    expect(within(card).getByText('2026-11-30: $110.00')).toBeInTheDocument()
    const gone = screen.getByRole('figure', { name: 'GONE price' })
    expect(await within(gone).findByText('The price service is busy. Reload in a minute.')).toBeInTheDocument()
  })

  it('lets the chart timeline be changed, loading longer history only when asked', async () => {
    const asked: (string | null)[] = []
    const year = [{ date: '2025-12-05', close: 100 }, { date: '2026-10-01', close: 110 }, { date: '2026-11-30', close: 120 }, { date: '2026-12-04', close: 125 }]
    server.use(
      http.get('/api/stocks/:symbol/prices', ({ params, request }) => {
        const years = new URL(request.url).searchParams.get('years')
        if (params.symbol === 'TOP') asked.push(years)
        const closes = years === '5' ? [] : years === '2' ? [{ date: '2025-01-03', close: 50 }, ...year] : year
        return HttpResponse.json({ configured: true, symbol: params.symbol, stale: false, problem: null, closes })
      }),
    )
    setup('/weekly?past=1')
    await open()
    const card = await screen.findByRole('figure', { name: 'TOP price' })
    const press = (name: string) => userEvent.click(within(card).getByRole('button', { name }))
    expect(await within(card).findByRole('button', { name: '1 month' })).toHaveAttribute('aria-pressed', 'true')
    expect(within(card).getByText(/\+4.2% since 2026-11-30/)).toBeInTheDocument()
    await press('3 months')
    expect(within(card).getByText(/\+13.6% since 2026-10-01/)).toBeInTheDocument()
    expect(asked).toEqual([null])
    await press('2 years')
    expect(await within(card).findByText(/\+150.0% since 2025-01-03/)).toBeInTheDocument()
    await press('1 year')
    expect(within(card).getByText(/\+25.0% since 2025-12-05/)).toBeInTheDocument()
    await press('5 years')
    expect(await within(card).findByText('The longer history is not available just now.')).toBeInTheDocument()
    expect(within(card).getByRole('img')).toBeInTheDocument()
    expect(asked).toEqual([null, '2', '5'])
  })

  it('shows unconfirmed headlines with their publisher, link and label', async () => {
    const headline = (title: string, url: string) => ({ title, url, publisher: 'Benzinga', available_at: '2026-11-29', claims: ['ceo_departure'] })
    const flagged = name('AAA', {
      data: { news: { status: 'used', unconfirmed: [headline('CEO resigns', 'https://example.com/a'), headline('CEO ousted', 'javascript:alert(1)')], unconfirmed_omitted: 4 } },
    })
    setup('/weekly?past=1', { ...decisions, names: [flagged, name('BBB')] })
    await open()
    const ranked = await screen.findByRole('region', { name: 'Ranked results' })
    const rows = bodyRows(ranked)
    expect(within(rows[0]).getByText('Unconfirmed news')).toBeInTheDocument()
    expect(within(rows[1]).queryByText('Unconfirmed news')).not.toBeInTheDocument()
    await userEvent.click(within(ranked).getByText('AAA: 2 unconfirmed'))
    const link = within(ranked).getByRole('link', { name: 'CEO resigns' })
    expect(link).toHaveAttribute('href', 'https://example.com/a')
    expect(link).toHaveAttribute('rel', 'noopener noreferrer')
    expect(within(ranked).queryByRole('link', { name: 'CEO ousted' })).not.toBeInTheDocument()
    expect(within(ranked).getAllByText(/Unconfirmed, not used. Benzinga, 2026-11-29. Claim: ceo departure/)).toHaveLength(2)
    expect(within(ranked).getByText('4 older unconfirmed headlines are not listed.')).toBeInTheDocument()
  })

  it('flags unstable and near-threshold names, shows their runs and why news was not used', async () => {
    const shaky = name('AAA', { scores: [0.6, 0.1, 0.7], spread: 0.6, unstable: true, data: { news: { status: 'not_used', reason: 'disabled' } } })
    const edge = name('BBB', { scores: [0.25, 0.25, 0.25], spread: 0, near_threshold: true, data: { news: { status: 'none', reason: 'fetch_failure' } } })
    setup('/weekly?past=1', { ...decisions, names: [shaky, edge, name('CCC')] })
    await open()
    const rows = bodyRows(await screen.findByRole('region', { name: 'Ranked results' }))
    expect(within(rows[0]).getByText('Unstable')).toBeInTheDocument()
    expect(within(rows[0]).getByText('News not used: disabled for this method')).toBeInTheDocument()
    expect(within(rows[1]).getByText('Near threshold')).toBeInTheDocument()
    expect(within(rows[1]).getByText('News not used: the news fetch failed')).toBeInTheDocument()
    expect(within(rows[2]).queryByText('Unstable')).not.toBeInTheDocument()
    expect(within(rows[2]).queryByText('Near threshold')).not.toBeInTheDocument()
  })

  it('shows the runs behind a score on the stock page', async () => {
    const shaky = name('RUNS', { scores: [0.15, 0.25, 0.2], spread: 0.1 })
    server.use(
      http.get('/api/stocks/RUNS', () =>
        HttpResponse.json({ symbol: 'RUNS', entries: [], latest: { as_of: '2026-11-30', report_id: 'w', name: shaky } }),
      ),
    )
    setup('/stocks/RUNS')
    expect(await screen.findByText('Runs: 0.15, 0.25, 0.20 (spread 0.10)')).toBeInTheDocument()
  })

  it('shows a stock page unconfirmed headlines', async () => {
    const flagged = name('RUMOR', {
      data: { news: { status: 'none', unconfirmed: [{ title: 'Founder dies', url: '', publisher: '', available_at: '2026-11-29', claims: ['death'] }] } },
    })
    server.use(
      http.get('/api/stocks/RUMOR', () =>
        HttpResponse.json({ symbol: 'RUMOR', entries: [], latest: { as_of: '2026-11-30', report_id: 'w', name: flagged } }),
      ),
    )
    setup('/stocks/RUMOR')
    expect(await screen.findByText('Founder dies')).toBeInTheDocument()
    expect(screen.getByText(/Unconfirmed, not used. Unknown publisher/)).toBeInTheDocument()
    expect(screen.getByText('Unconfirmed news')).toBeInTheDocument()
  })

  it('opens a stock page with its history and cases, without cited figures', async () => {
    setup('/weekly?past=1')
    await open()
    await userEvent.click(within(await screen.findByRole('table', { name: 'Buy' })).getByRole('link', { name: 'TOP' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'TOP' })).toBeInTheDocument()
    expect(await screen.findByText('bull TOP')).toBeInTheDocument()
    expect(screen.getByText('bear TOP')).toBeInTheDocument()
    expect(screen.queryByRole('rowheader', { name: 'revenue' })).not.toBeInTheDocument()
    expect(screen.queryByText('Cited figures')).not.toBeInTheDocument()
    const dates = screen.getAllByRole('rowheader', { name: /2026-/ }).map((c) => c.textContent)
    expect(dates).toEqual(['2026-11-30', '2026-11-23'])
    expect(screen.getByRole('button', { name: 'Analyze TOP' })).toBeEnabled()
  })

  it('shows the screen facts of each call and the names the sector cap passed over', async () => {
    const buy = name('BUY', { action: 'Buy', score: 0.4, weight: 0.2, price: 100, price_date: '2026-11-27', screen_rank: 1, sector: 'Energy', stop_loss: 90, stop_distance: 0.1, target: 120 })
    const sell = name('SELL', { action: 'Sell', score: -0.4, screen_rank: 6, sector: 'Utilities', low_evidence: '0 stored headlines in 30 days' })
    setup('/weekly?past=1', { ...decisions, names: [buy, sell], excluded: [{ ticker: 'VLO', sector: 'Energy', screen_rank: 3, reason: 'sector cap' }] })
    await open()
    const ranked = await screen.findByRole('region', { name: 'Ranked results' })
    const row = within(within(ranked).getByRole('table', { name: 'Buy' })).getAllByRole('row')[1]
    expect(within(row).getAllByRole('cell').slice(0, 8).map((c) => c.textContent)).toEqual(['0.40', '1', 'Energy', '100.00 (2026-11-27)', '90.00', '10.0%', '120.00', '20.0%'])
    expect(within(ranked).getByText('Cash: 80.0%')).toBeInTheDocument()
    const sold = within(ranked).getByRole('table', { name: 'Sell' })
    expect(within(sold).getByText('Low evidence: 0 stored headlines in 30 days')).toBeInTheDocument()
    expect(within(sold).queryByRole('columnheader', { name: 'Target' })).not.toBeInTheDocument()
    expect(within(ranked).getByRole('heading', { name: 'Hold' }).nextElementSibling).toHaveTextContent('None.')
    expect(within(ranked).getByText('VLO (Energy, screen rank 3)')).toBeInTheDocument()
  })

  it('says a week has no Buy and sets the closest Holds apart', async () => {
    const holds = ['A', 'B', 'C', 'D', 'E', 'F'].map((t) => name(t))
    setup('/weekly?past=1', { ...decisions, names: holds })
    await open()
    const ranked = await screen.findByRole('region', { name: 'Ranked results' })
    expect(within(ranked).getByText('No Buy candidates this week.')).toBeInTheDocument()
    expect(within(ranked).getByText('Cash: 100.0%')).toBeInTheDocument()
    expect(bodyRows(within(ranked).getByRole('table', { name: 'Closest Holds' }))).toHaveLength(5)
    expect(bodyRows(within(ranked).getByRole('table', { name: 'Other Holds' }))).toHaveLength(1)
    expect(within(ranked).queryByText(/sector cap/)).not.toBeInTheDocument()
  })

  it('shows a ticker report without weekly messages', async () => {
    setup('/weekly?past=1', { ...decisions, weekly: false, changes: null, names: [name('ONE')] })
    await open()
    const ranked = await screen.findByRole('region', { name: 'Ranked results' })
    expect(within(ranked).getByRole('table', { name: 'Hold' })).toBeInTheDocument()
    expect(within(ranked).queryByText(/No Buy candidates|Cash:/)).not.toBeInTheDocument()
    expect(within(ranked).queryByRole('heading', { name: 'Sell' })).not.toBeInTheDocument()
  })
})
