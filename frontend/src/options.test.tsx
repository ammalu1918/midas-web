import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from './test/server'
import App from './App'
import Report from './components/Report'

beforeEach(() => window.localStorage.clear())

function renderApp(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}
const signedIn = (email = 'a@example.com') => http.get('/api/me', () => HttpResponse.json({ email }))

describe('report tools', () => {
  const markdown = '# T\n\n## Picks\n\n| Ticker | Weight |\n| --- | --- |\n| AAA | 5% |\n\n## Skipped\n\nnone'

  it('renders markdown tables and section buttons', () => {
    render(<Report markdown={markdown} />)
    expect(screen.getByRole('table')).toBeInTheDocument()
    expect(screen.getByRole('cell', { name: 'AAA' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Picks' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Skipped' })).toBeInTheDocument()
  })

  it('copies the markdown', async () => {
    const user = userEvent.setup()
    render(<Report markdown={markdown} />)
    await user.click(screen.getByRole('button', { name: 'Copy' }))
    expect(await screen.findByRole('button', { name: 'Copied' })).toBeInTheDocument()
    expect(await navigator.clipboard.readText()).toBe(markdown)
  })

  it('prints', async () => {
    const print = vi.fn()
    vi.stubGlobal('print', print)
    render(<Report markdown="x" />)
    await userEvent.click(screen.getByRole('button', { name: 'Print' }))
    expect(print).toHaveBeenCalledOnce()
    vi.unstubAllGlobals()
  })
})

describe('layout options', () => {
  it('applies and remembers the theme', async () => {
    server.use(signedIn())
    renderApp('/weekly')
    await userEvent.selectOptions(await screen.findByRole('combobox', { name: 'Theme' }), 'dark')
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(window.localStorage.getItem('midas.theme')).toBe('"dark"')
  })

  it('collapses the menu and keeps the link names', async () => {
    server.use(signedIn())
    renderApp('/weekly')
    await userEvent.click(await screen.findByRole('button', { name: 'Collapse menu' }))
    expect(screen.getByRole('button', { name: 'Expand menu' })).toHaveAttribute('aria-expanded', 'false')
    expect(screen.getByRole('link', { name: 'Watchlist' })).toBeInTheDocument()
  })
})

