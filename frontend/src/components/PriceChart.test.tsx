import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from '../test/server'
import { AuthProvider } from '../auth/AuthContext'
import { PriceCard } from './PriceChart'

// Seven sessions with a weekend between them.
const closes = ['2026-11-27', '2026-11-30', '2026-12-01', '2026-12-02', '2026-12-03', '2026-12-04', '2026-12-07'].map(
  (date, i) => ({ date, close: 100 + i * 10 }),
)

function show(latest: object | null) {
    server.use(
      http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
      http.get('/api/stocks/AAA/prices', () =>
        HttpResponse.json({ configured: true, symbol: 'AAA', closes, latest, stale: false, problem: null }),
      ),
    )
    render(
      <MemoryRouter>
        <AuthProvider>
          <PriceCard symbol="AAA" />
        </AuthProvider>
      </MemoryRouter>,
    )
}

describe('short timelines', () => {
  it('measures one and five sessions back', async () => {
    show(null)
    await userEvent.click(await screen.findByRole('button', { name: '1 day' }))
    expect(screen.getByText(/\+6\.7% since 2026-12-04/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: '5 days' }))
    expect(screen.getByText(/\+45\.5% since 2026-11-30/)).toBeInTheDocument()
  })

  it('ends with the latest delayed price when there is one', async () => {
    show({ date: '2026-12-08', price: 320 })
    await userEvent.click(await screen.findByRole('button', { name: '1 day' }))
    expect(screen.getByText(/Delayed price 2026-12-08\. \+100\.0% since 2026-12-07/)).toBeInTheDocument()
  })
})
