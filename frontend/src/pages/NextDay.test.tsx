import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from '../test/server'
import App from '../App'

const record = { from: '2026-12-08', days: 0, trades: 0, mean: 0, market: 0, hit: 0, rows: [] }

describe('next day', () => {
  it('warns that the rule failed, shows matches and updates', async () => {
    server.use(
      http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
      http.get('/api/next-day', () => HttpResponse.json({ as_of: '2026-12-07', picks: [], record, problems: [] })),
      http.post('/api/next-day/update', () =>
        HttpResponse.json({
          as_of: '2026-12-09',
          picks: [{ ticker: 'AAA', close: 99.5, volume_multiple: 3.92 }],
          record: {
            ...record, days: 1, trades: 1, mean: -0.008, market: 0.003,
            rows: [{ day: '2026-12-08', tickers: ['BBB'], return: -0.008, market: 0.003 }],
          },
          problems: [],
        }),
      ),
    )
    render(
      <MemoryRouter initialEntries={['/next-day']}>
        <App />
      </MemoryRouter>,
    )
    expect(await screen.findByText('No stock matched that day.')).toBeInTheDocument()
    expect(screen.getByText(/This rule failed its test/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Update prices' }))
    expect(await screen.findByRole('table', { name: 'Matches' })).toHaveTextContent('AAA$99.503.9×')
    expect(screen.getByRole('table', { name: 'What past lists did next day' })).toHaveTextContent('-0.80%')
  })
})
