import { describe, expect, it } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from '../../test/server'
import App from '../../App'

const usage = { model: 'claude-sonnet-5-5', calls: 10, input_tokens: 180000, cache_write_tokens: 1000, cache_read_tokens: 4000, output_tokens: 15000, cost_usd: 0.51 }
const row = (id: string, extra: object = {}) => ({
  id, kind: 'weekly', symbol: null, mode: 'balanced', shortlist: 10, team: false, as_of: '2026-11-30',
  completed_at: new Date().toISOString(), mine: true, usage: null, ...extra,
})

function setup(reports: unknown[]) {
  server.use(
    http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
    http.get('/api/token-usage', () => HttpResponse.json({ reports })),
  )
  render(
    <MemoryRouter initialEntries={['/costs']}>
      <App />
    </MemoryRouter>,
  )
}

describe('token costs', () => {
  it('totals what was counted and says what was not', async () => {
    setup([
      row('a', { usage }),
      row('b', { mode: 'momentum', mine: false }),
      row('c', { kind: 'ticker', symbol: 'ECHO', shortlist: null, team: null, completed_at: '2020-01-05T00:00:00Z' }),
    ])
    await userEvent.click(await screen.findByRole('tab', { name: 'By report type' }))
    const byType = await screen.findByRole('table', { name: 'By report type' })
    await userEvent.click(screen.getByRole('tab', { name: 'By report' }))
    const table = await screen.findByRole('table', { name: 'By report' })
    expect(screen.getByText('Estimated cost', { selector: 'dt' }).nextElementSibling).toHaveTextContent('$0.51')
    expect(screen.getByText('Input tokens', { selector: 'dt' }).nextElementSibling).toHaveTextContent('185,000')
    expect(screen.getByRole('note')).toHaveTextContent('1 reports have no token count')
    expect(within(table).getByText('No model')).toBeInTheDocument()
    expect(within(table).getByText('Not recorded')).toBeInTheDocument()
    expect(within(byType).getByRole('row', { name: /Weekly momentum/ })).toHaveTextContent('$0.00')
    await userEvent.selectOptions(screen.getByLabelText(/Period/), 'month')
    expect(within(table).queryByText(/ECHO/)).not.toBeInTheDocument()
    expect(screen.queryByRole('note')).not.toBeInTheDocument()
  })

  it('says when there is nothing yet', async () => {
    setup([])
    expect(await screen.findByText('Saved reports will appear here.')).toBeInTheDocument()
  })
})
