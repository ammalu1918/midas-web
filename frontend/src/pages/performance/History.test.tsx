import { afterEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from '../../test/server'
import App from '../../App'

const week = (id: string, asOf: string, picks: string[] | null) => ({
  id, kind: 'weekly', shortlist: 10, team: false, symbol: null, as_of: asOf, completed_at: `${asOf}T10:00:00+00:00`, picks, deletable: false,
})
const mine = {
  id: 't', kind: 'ticker', symbol: 'MSFT', as_of: null, completed_at: '2026-12-02T10:00:00+00:00', picks: null,
  deletable: true,
}
const older = week('old', '2026-11-23', ['AAA', 'BBB'])
const newer = week('new', '2026-11-30', ['BBB', 'CCC'])
const all = [mine, newer, older]

function setup(reports: object[] = all) {
  server.use(
    http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
    http.get('/api/reports', () => HttpResponse.json({ reports })),
    http.get('/api/reports/:id', ({ params }) =>
      HttpResponse.json({ ...all.find((r) => r.id === params.id), markdown: `Body of ${String(params.id)}` }),
    ),
  )
  render(
    <MemoryRouter initialEntries={['/weekly?past=1']}>
      <App />
    </MemoryRouter>,
  )
}

afterEach(() => vi.unstubAllGlobals())

describe('history', () => {
  it('opens a saved report', async () => {
    setup()
    await userEvent.click(await screen.findByRole('button', { name: /^Open MSFT analysis/ }))
    expect(await screen.findByText('Body of t')).toBeInTheDocument()
  })

  it('compares two weeks and lists added and dropped picks', async () => {
    setup()
    const compare = await screen.findByRole('button', { name: 'Compare two weekly reports' })
    expect(compare).toBeDisabled()
    // newest ticked first: the comparison must still run from the older week to the newer
    await userEvent.click(screen.getByRole('checkbox', { name: /as of 2026-11-30/ }))
    await userEvent.click(screen.getByRole('checkbox', { name: /as of 2026-11-23/ }))
    await userEvent.click(compare)
    expect(await screen.findByText('Body of old')).toBeInTheDocument()
    expect(screen.getByText('Body of new')).toBeInTheDocument()
    expect(screen.getByText('Added').nextElementSibling).toHaveTextContent('CCC')
    expect(screen.getByText('Dropped').nextElementSibling).toHaveTextContent('AAA')
  })

  it('offers delete only where allowed, and removes after confirming', async () => {
    const confirm = vi.fn().mockReturnValueOnce(false).mockReturnValue(true)
    vi.stubGlobal('confirm', confirm)
    let deletes = 0
    server.use(
      http.delete('/api/reports/t', ({ request }) => {
        deletes++
        expect(request.headers.get('X-Requested-With')).toBe('midas-web')
        return new HttpResponse(null, { status: 204 })
      }),
    )
    setup()
    const button = await screen.findByRole('button', { name: /^Delete MSFT analysis/ })
    expect(screen.getAllByRole('button', { name: /^Delete/ })).toHaveLength(1)
    await userEvent.click(button)
    expect(deletes).toBe(0)
    await userEvent.click(button)
    await vi.waitFor(() => expect(screen.queryByText('MSFT analysis')).not.toBeInTheDocument())
    expect(deletes).toBe(1)
  })

  it('shows the report asked for last, even if an earlier one answers later', async () => {
    let release = () => {}
    const slow = new Promise<void>((resolve) => (release = resolve))
    setup()
    server.use(
      http.get('/api/reports/:id', async ({ params }) => {
        if (params.id === 't') await slow
        return HttpResponse.json({ ...all.find((r) => r.id === params.id), markdown: `Body of ${String(params.id)}` })
      }),
    )
    await userEvent.click(await screen.findByRole('button', { name: /^Open MSFT analysis/ }))
    await userEvent.click(screen.getByRole('button', { name: /^Open Weekly top 10, as of 2026-11-30/ }))
    expect(await screen.findByText('Body of new')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: /as of 2026-11-30/ })).toHaveFocus()
    release()
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(screen.queryByText('Body of t')).not.toBeInTheDocument()
  })

  it('says when there is nothing saved', async () => {
    setup([])
    expect(await screen.findByText('Completed reports will appear here.')).toBeInTheDocument()
  })
})
