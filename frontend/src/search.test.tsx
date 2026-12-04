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

  it('refills the box when the same symbol is searched again', async () => {
    server.use(signedIn())
    const search = await renderAt('/ticker')
    await userEvent.type(search, 'aapl{Enter}')
    const box = screen.getByLabelText('Ticker symbol')
    await userEvent.clear(box)
    await userEvent.type(search, 'aapl{Enter}')
    expect(box).toHaveValue('aapl')
  })

  it('keeps a running report when another symbol is searched', async () => {
    server.use(
      signedIn(),
      http.post('/api/reports/ticker', () =>
        HttpResponse.json({ id: 't1', kind: 'ticker', status: 'running' }, { status: 202 }),
      ),
    )
    const search = await renderAt('/ticker')
    await userEvent.type(screen.getByLabelText('Ticker symbol'), 'AAPL')
    await userEvent.click(screen.getByRole('button', { name: 'Get report' }))
    await screen.findByText('Researching, this can take a few minutes…')
    await userEvent.type(search, 'msft{Enter}')
    expect(screen.getByLabelText('Ticker symbol')).toHaveValue('msft')
    expect(screen.getByText('Researching, this can take a few minutes…')).toBeInTheDocument()
  })

  it('fills in the ticker page without starting a report', async () => {
    let started = 0
    server.use(
      http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
      http.post('/api/reports/ticker', () => {
        started++
        return HttpResponse.json({ id: 't1', kind: 'ticker', status: 'queued' }, { status: 202 })
      }),
    )
    render(
      <MemoryRouter initialEntries={['/weekly']}>
        <App />
      </MemoryRouter>,
    )
    const search = await screen.findByRole('searchbox', { name: 'Search for a ticker' })
    await userEvent.type(search, 'ftnt{Enter}')
    expect(await screen.findByLabelText('Ticker symbol')).toHaveValue('ftnt')
    await userEvent.clear(search)
    await userEvent.type(search, 'aapl{Enter}')
    expect(screen.getByLabelText('Ticker symbol')).toHaveValue('aapl')
    expect(started).toBe(0)
  })
})
