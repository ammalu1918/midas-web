import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from './test/server'
import App from './App'

const signedIn = () => http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' }))

function renderAt(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
  return screen.findByRole('searchbox', { name: 'Search for a ticker' })
}

describe('top bar search', () => {
  it('ignores an empty search', async () => {
    server.use(signedIn())
    const search = await renderAt('/weekly')
    await userEvent.type(search, '   {Enter}')
    expect(screen.getByRole('heading', { name: 'Weekly top 10' })).toBeInTheDocument()
  })

  it("opens the stock's page without starting a report", async () => {
    let started = 0
    server.use(
      signedIn(),
      http.get('/api/stocks/:symbol', ({ params }) => HttpResponse.json({ symbol: params.symbol, latest: null, entries: [] })),
      http.post('/api/reports/ticker', () => {
        started++
        return HttpResponse.json({ id: 't1', kind: 'ticker', status: 'queued' }, { status: 202 })
      }),
    )
    const search = await renderAt('/weekly')
    await userEvent.type(search, 'ftnt{Enter}')
    expect(await screen.findByRole('heading', { level: 1, name: 'FTNT' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Analyze FTNT' })).toBeEnabled()
    expect(started).toBe(0)
  })
})
