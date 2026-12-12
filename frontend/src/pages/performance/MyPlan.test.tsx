import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from '../../test/server'
import App from '../../App'

describe('my plan', () => {
  it('shows the trades and records them only when asked and confirmed', async () => {
    const sent: unknown[] = []
    server.use(
      http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
      http.get('/api/plan', () =>
        HttpResponse.json({
          active: 20, as_of: '2026-12-04', stale: false, total: 10000, left_alone: [],
          rows: [{ symbol: 'SPY', part: 'core', price: 500, value: 0, target: 8000, action: 'buy', quantity: 16 }],
        }),
      ),
      http.post('/api/plan/apply', async ({ request }) => {
        sent.push(await request.json())
        return new HttpResponse(null, { status: 204 })
      }),
    )
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValue(true)
    render(
      <MemoryRouter initialEntries={['/plan']}>
        <App />
      </MemoryRouter>,
    )
    expect(await screen.findByRole('table', { name: 'Plan' })).toHaveTextContent('Buy 16')
    await userEvent.click(screen.getByRole('button', { name: 'Record these pretend trades' }))
    expect(sent).toEqual([])
    await userEvent.click(screen.getByRole('button', { name: 'Record these pretend trades' }))
    expect(await screen.findByText('Recorded.')).toBeInTheDocument()
    expect(sent).toEqual([{ active: 20 }])
    confirm.mockRestore()
  })
})
