import { describe, expect, it, vi } from 'vitest'
import { act, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from '../../test/server'
import App from '../../App'
import { taxByYear } from '../../tax'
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
    expect(levelPrice('-10%', 200, 'stop')).toBe(180)
    expect(levelPrice('10%', 200, 'stop')).toBe(180)
    expect(levelPrice('20%', 200, 'target')).toBe(240)
    expect(levelPrice('$95.5', 200, 'stop')).toBe(95.5)
    expect(levelPrice('', 200, 'stop')).toBeNull()
    expect(levelPrice('soon', 200, 'target')).toBeNaN()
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
      <MemoryRouter initialEntries={['/portfolio']}>
        <App />
      </MemoryRouter>,
    )
    await userEvent.click(await screen.findByRole('tab', { name: 'Estimated tax' }))
    expect(await screen.findByRole('table', { name: 'Tax by year' })).toHaveTextContent('$24.00')
    await userEvent.click(screen.getByRole('tab', { name: 'Trade' }))
    await userEvent.type(screen.getByLabelText('Amount ($)'), '1000')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(sent[0]).toMatchObject({ kind: 'deposit', quantity: 1000, price: 1, symbol: null })
    await userEvent.type(screen.getByLabelText('Amount ($)'), '9')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Not enough cash.')
  })

  it('shows a sale made by itself within a minute', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let entries: unknown[] = []
    server.use(
      http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
      http.get('/api/paper', () => HttpResponse.json({ ...account, entries })),
    )
    render(
      <MemoryRouter initialEntries={['/portfolio']}>
        <App />
      </MemoryRouter>,
    )
    await userEvent.click(await screen.findByRole('tab', { name: 'Entries' }))
    entries = [{ id: 1, kind: 'sell', day: '2026-12-10', symbol: 'AAA', quantity: 1, price: 90, note: 'stop loss' }]
    await act(() => vi.advanceTimersByTimeAsync(60_000))
    expect(await screen.findByText('(stop loss)')).toBeInTheDocument()
    vi.useRealTimers()
  })

  it('says beside the holding whether a level was saved', async () => {
    const holding = { symbol: 'AAA', quantity: 5, cost: 500, price: 100, value: 500, gain: 0, stop: null as number | null, target: null }
    let refuse = true
    server.use(
      http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
      http.get('/api/paper', () => HttpResponse.json({ ...account, holdings: [holding] })),
      http.put('/api/paper/levels/AAA', () => {
        if (refuse) return HttpResponse.json({ error: { code: 'REFUSED', message: 'A stop loss must be below the price.' } }, { status: 409 })
        holding.stop = 90
        return new HttpResponse(null, { status: 204 })
      }),
    )
    render(
      <MemoryRouter initialEntries={['/portfolio']}>
        <App />
      </MemoryRouter>,
    )
    await userEvent.type(await screen.findByLabelText('AAA stop loss'), '150')
    await userEvent.click(screen.getByRole('button', { name: 'Set' }))
    const form = screen.getByRole('form', { name: 'AAA stop loss and target' })
    expect(await within(form).findByRole('alert')).toHaveTextContent('Not saved. A stop loss must be below the price.')
    refuse = false
    await userEvent.click(screen.getByRole('button', { name: 'Set' }))
    expect(await screen.findByText('Saved: stop $90.00')).toBeInTheDocument()
  })

  it('lists the ten newest entries, filters them and can show all', async () => {
    const entries = Array.from({ length: 12 }, (_, i) => ({
      id: i + 1, kind: i % 3 === 0 ? 'sell' : 'buy', day: `2026-11-${String(i + 1).padStart(2, '0')}`,
      symbol: i === 0 ? 'OLD' : 'AAA', quantity: 1, price: 10,
    }))
    server.use(
      http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
      http.get('/api/paper', () => HttpResponse.json({ ...account, entries })),
    )
    render(
      <MemoryRouter initialEntries={['/portfolio']}>
        <App />
      </MemoryRouter>,
    )
    await userEvent.click(await screen.findByRole('tab', { name: 'Entries' }))
    const table = await screen.findByRole('table', { name: 'Entries' })
    expect(within(table).getAllByRole('row')).toHaveLength(11) // header and ten
    expect(within(table).queryByText('OLD')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Show all 12' }))
    expect(within(screen.getByRole('table', { name: 'Entries' })).getByText('OLD')).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Show ticker'), 'old')
    expect(within(screen.getByRole('table', { name: 'Entries' })).getAllByRole('row')).toHaveLength(2)
    await userEvent.clear(screen.getByLabelText('Show ticker'))
    await userEvent.selectOptions(screen.getByLabelText('Show type'), 'sell')
    expect(within(screen.getByRole('table', { name: 'Entries' })).getAllByRole('row')).toHaveLength(5) // header and four sells
  })
})
