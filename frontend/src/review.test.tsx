import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from './test/server'
import App from './App'
import Report from './components/Report'

beforeEach(() => window.localStorage.clear())
afterEach(() => vi.restoreAllMocks())

function renderApp(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}
const signedIn = http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' }))
const job = (extra: object) => HttpResponse.json({ id: 'j', kind: 'weekly', status: 'running', ...extra })

describe('leaving a page while a report runs', () => {
  it('picks the weekly report and its settings up again without starting another', async () => {
    let starts = 0
    let done = false
    server.use(
      signedIn,
      http.post('/api/reports/weekly', () => {
        starts++
        return job({})
      }),
      http.get('/api/jobs/j', () => (done ? job({ status: 'completed', report: { markdown: 'Finished body' } }) : job({}))),
      http.get('/api/watchlist', () => HttpResponse.json({ symbols: [], limit: 20 })),
    )
    renderApp('/weekly')
    await userEvent.selectOptions(await screen.findByLabelText('Shortlist size'), '5')
    await userEvent.click(screen.getByRole('button', { name: "Get this week's top 5" }))
    await screen.findByText(/Researching/)
    await userEvent.click(screen.getByRole('link', { name: 'Watchlist' }))
    done = true
    await userEvent.click(screen.getByRole('link', { name: 'Weekly top 10' }))
    expect(screen.getByLabelText('Shortlist size')).toHaveValue('5')
    expect(await screen.findByText('Finished body')).toBeInTheDocument()
    expect(starts).toBe(1)
    expect(window.sessionStorage.length).toBe(0)
  })

  it('retries the symbol that failed, not what has been typed since', async () => {
    const sent: unknown[] = []
    server.use(
      signedIn,
      http.post('/api/reports/ticker', async ({ request }) => {
        sent.push(await request.json())
        return HttpResponse.json({ id: 't', kind: 'ticker', status: 'rejected', message: 'no' })
      }),
    )
    renderApp('/ticker')
    const box = await screen.findByLabelText('Ticker symbol')
    await userEvent.type(box, 'aapl')
    await userEvent.click(screen.getByRole('button', { name: 'Get report' }))
    await screen.findByRole('button', { name: 'Try again' })
    await userEvent.clear(box)
    await userEvent.type(box, 'msft')
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await vi.waitFor(() => expect(sent).toEqual([{ ticker: 'AAPL' }, { ticker: 'AAPL' }]))
  })
})

describe('remembered preferences', () => {
  it('restores the theme and the collapsed menu', async () => {
    server.use(signedIn)
    const first = renderApp('/weekly')
    await userEvent.selectOptions(await screen.findByRole('combobox', { name: 'Theme' }), 'dark')
    await userEvent.click(screen.getByRole('button', { name: 'Collapse menu' }))
    first.unmount()
    renderApp('/weekly')
    expect(await screen.findByRole('combobox', { name: 'Theme' })).toHaveValue('dark')
    expect(screen.getByRole('button', { name: 'Expand menu' })).toBeInTheDocument()
  })
})

describe('report tools', () => {
  it('downloads the markdown', async () => {
    const names: string[] = []
    URL.createObjectURL = vi.fn(() => 'blob:x')
    URL.revokeObjectURL = vi.fn()
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      names.push(this.download)
    })
    render(<Report markdown="x" name="weekly" />)
    await userEvent.click(screen.getByRole('button', { name: 'Download' }))
    expect(names).toEqual(['weekly.md'])
  })

  it('jumps to a section', async () => {
    const jumped: string[] = []
    Element.prototype.scrollIntoView = function (this: Element) {
      jumped.push(this.textContent ?? '')
    }
    render(<Report markdown={'## First\n\n## Second'} />)
    await userEvent.click(screen.getByRole('button', { name: 'Second' }))
    expect(jumped).toEqual(['Second'])
  })

  it('says when copying is impossible', async () => {
    const user = userEvent.setup()
    vi.spyOn(navigator, 'clipboard', 'get').mockReturnValue(undefined as unknown as Clipboard)
    render(<Report markdown="x" />)
    await user.click(screen.getByRole('button', { name: 'Copy' }))
    expect(await screen.findByRole('button', { name: 'Copy failed' })).toBeInTheDocument()
  })
})
