import { describe, expect, it } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { server } from '../test/server'
import MomentumWeek from './MomentumWeek'

const week = (as_of: string, extra: object) => ({
  as_of, report_id: as_of, status: 'pending', start: null, end: null, pick_return: null,
  spy_return: null, difference: null, picks: [], ...extra,
})

describe('momentum over one week', () => {
  it('shows the backtest and the saved reports', async () => {
    server.use(
      http.get('/api/momentum-week', () =>
        HttpResponse.json({
          configured: true,
          problem: null,
          weeks: [week('2026-12-04', {}), week('2026-11-30', { status: 'complete', pick_return: -0.012, spy_return: 0.003 })],
        }),
      ),
    )
    render(<MomentumWeek />)
    const saved = await screen.findByRole('table', { name: 'Saved reports, one week on' })
    expect(within(saved).getByRole('row', { name: /2026-12-04/ })).toHaveTextContent('Week not over')
    expect(within(saved).getByRole('row', { name: /2026-11-30/ })).toHaveTextContent('-1.20%+0.30%')
    expect(screen.getByRole('table', { name: 'Backtest, average week' })).toHaveTextContent('+1.07%')
  })
})
