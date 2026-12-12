import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from '../../test/server'
import App from '../../App'

const week = (extra: object) => ({
  as_of: '2026-11-30', report_id: 'w', status: 'complete', start: '2026-11-27', end: '2026-12-02',
  pick_return: 0.05, spy_return: 0.02, difference: 0.03, picks: [], ...extra,
})

function setup(...replies: object[]) {
  let call = 0
  server.use(
    http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
    http.get('/api/track-record', () => HttpResponse.json(replies[Math.min(call++, replies.length - 1)])),
  )
  render(
    <MemoryRouter initialEntries={['/track-record']}>
      <App />
    </MemoryRouter>,
  )
}

describe('track record', () => {
  it('shows the returns and dates used', async () => {
    setup({ configured: true, problem: null, weeks: [week({})] })
    expect(await screen.findByRole('cell', { name: '+5.00%' })).toBeInTheDocument()
    expect(screen.getByRole('cell', { name: '+2.00%' })).toBeInTheDocument()
    expect(screen.getByRole('cell', { name: '+3.00%' })).toBeInTheDocument()
    expect(screen.getByText('Closes 2026-11-27 to 2026-12-02')).toBeInTheDocument()
  })

  it('shows no total for a pending week and fills it in on refresh', async () => {
    const pending = week({ status: 'pending', end: null, pick_return: null, spy_return: null, difference: null })
    setup({ configured: true, problem: 'rate_limited', weeks: [pending] }, { configured: true, problem: null, weeks: [week({})] })
    expect(await screen.findByText(/Pending/)).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('limiting requests')
    expect(screen.getAllByRole('cell', { name: '–' })).toHaveLength(3)
    await userEvent.click(screen.getByRole('button', { name: 'Refresh' }))
    expect(await screen.findByRole('cell', { name: '+5.00%' })).toBeInTheDocument()
  })

  it('says when it is not configured', async () => {
    setup({ configured: false, problem: null, weeks: [] })
    expect(await screen.findByText(/not configured/)).toBeInTheDocument()
  })
})
