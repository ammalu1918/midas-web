import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from '../test/server'
import App from '../App'

function setup(reply: () => Response) {
  const bodies: unknown[] = []
  server.use(
    http.get('/api/me', () => HttpResponse.json({ email: 'a@example.com' })),
    http.post('/api/reports/weekly', async ({ request }) => {
      bodies.push(await request.json())
      return reply()
    }),
  )
  render(
    <MemoryRouter initialEntries={['/weekly']}>
      <App />
    </MemoryRouter>,
  )
  return bodies
}

const rejected = () => HttpResponse.json({ id: 'w', kind: 'weekly', status: 'rejected', message: 'no' }, { status: 202 })

describe('weekly settings', () => {
  it('starts with the defaults and warns about team cost before anything runs', async () => {
    const bodies = setup(rejected)
    expect(await screen.findByLabelText('Shortlist size')).toHaveValue('10')
    expect(screen.getByRole('checkbox', { name: 'Agent team' })).not.toBeChecked()
    expect(screen.getByText(/costs more model tokens/)).toBeInTheDocument()
    expect(screen.queryByText(/paper orders are left unchanged/)).not.toBeInTheDocument()
    expect(bodies).toEqual([])
    await userEvent.click(screen.getByRole('button', { name: "Get this week's top 10" }))
    await screen.findByRole('alert')
    expect(bodies).toEqual([{ shortlist: 10, team: false }])
  })

  it('sends the chosen settings', async () => {
    const bodies = setup(rejected)
    await userEvent.selectOptions(await screen.findByLabelText('Shortlist size'), '5')
    await userEvent.click(screen.getByRole('checkbox', { name: 'Agent team' }))
    expect(screen.getByText(/paper orders are left unchanged/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: "Get this week's top 5" }))
    await screen.findByRole('alert')
    expect(bodies).toEqual([{ shortlist: 5, team: true }])
  })

  it('explains a second run', async () => {
    setup(() => HttpResponse.json({ error: { code: 'TOO_MANY_JOBS', message: 'x' } }, { status: 429 }))
    await userEvent.click(await screen.findByRole('button', { name: "Get this week's top 10" }))
    expect(await screen.findByRole('alert')).toHaveTextContent('already have a weekly report running')
  })

  it('lets another run start after a report is shown', async () => {
    setup(() =>
      HttpResponse.json({ id: 'w', kind: 'weekly', status: 'completed', report: { markdown: 'Done body' } }, { status: 202 }),
    )
    await userEvent.click(await screen.findByRole('button', { name: "Get this week's top 10" }))
    expect(await screen.findByText('Done body')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: "Get this week's top 10" })).toBeEnabled()
  })
})
