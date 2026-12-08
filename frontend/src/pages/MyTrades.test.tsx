import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from '../test/server'
import App from '../App'
import { taxByYear } from '../tax'
import { levelPrice } from './MyTrades'

const sale = (gain: number, long_term: boolean) => ({
  symbol: 'AAA', quantity: 1, bought: '2025-01-01', sold: '2026-06-01', proceeds: 0, cost: 0, gain, long_term, wash: false,
})
const account = { cash: 500, deposited: 1000, value: 1100, spy_value: 1050, holdings: [], sales: [sale(100, false)], entries: [] }

describe('my trades', () => {
  it('nets gains and losses before taxing them', () => {
    const tax = (short: number, long: number) => taxByYear([sale(short, false), sale(long, true)], 30, 10)[0].tax
    expect(tax(100, 200)).toBeCloseTo(50)
    expect(tax(-100, 300)).toBeCloseTo(20)
    expect(tax(300, -100)).toBeCloseTo(60)
    expect(tax(-300, 100)).toBe(0)
  })

  it('reads a level as a price or a percentage from the average cost', () => {
    expect(levelPrice('-10%', 200)).toBe(180)
    expect(levelPrice('+20%', 200)).toBe(240)
    expect(levelPrice('$95.5', 200)).toBe(95.5)
    expect(levelPrice('', 200)).toBeNull()
    expect(levelPrice('soon', 200)).toBeNaN()
  })

  it('sends a deposit and shows why a buy is refused', async () => {
    const sent: unknown[] = []
    server.use(
      http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
      http.get('/api/paper', () => HttpResponse.json(account)),
      http.post('/api/paper/entries', async ({ request }) => {
        sent.push(await request.json())
        return sent.length === 1
          ? new HttpResponse(null, { status: 204 })
          : HttpResponse.json({ error: { code: 'REFUSED', message: 'Not enough cash.' } }, { status: 409 })
      }),
    )
    render(
      <MemoryRouter initialEntries={['/portfolio/mine']}>
        <App />
      </MemoryRouter>,
    )
    expect(await screen.findByRole('table', { name: 'Tax by year' })).toHaveTextContent('$24.00')
    await userEvent.type(screen.getByLabelText('Amount ($)'), '1000')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(sent[0]).toMatchObject({ kind: 'deposit', quantity: 1000, price: 1, symbol: null })
    await userEvent.type(screen.getByLabelText('Amount ($)'), '9')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Not enough cash.')
  })
})
