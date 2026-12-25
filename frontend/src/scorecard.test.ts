import { describe, expect, it } from 'vitest'
import type { WeekResult } from './api/client'
import { scorecard } from './scorecard'

const week = (pick: number | null, spy: number | null, returns: number[], status: WeekResult['status'] = 'complete'): WeekResult => ({
  as_of: '2026-12-04', report_id: 'x', status, start: null, end: null, pick_return: pick, spy_return: spy,
  difference: null, picks: returns.map((r) => ({ symbol: 'A', weight: 0.5, entry_date: '2026-12-07', return: r })),
})

describe('scorecard', () => {
  it('counts every Buy, wins and losses, and says when the history is short', () => {
    const s = scorecard([week(0.02, 0.01, [0.04, 0]), week(-0.01, 0.01, [-0.02, 0.0]), week(null, null, [], 'pending')])
    expect(s.weeks).toBe(2)
    expect(s.buys).toBe(4)
    expect(s.beat).toBe(1)
    expect(s.winRate).toBe(0.25)
    expect(s.averageWin).toBeCloseTo(0.04)
    expect(s.averageLoss).toBeCloseTo(-0.02 / 3)
    expect(s.tooShort).toBe(true)
    expect(s.lead).toBeCloseTo(-0.005)
    expect(s.worstLag).toBeCloseTo(-0.02)
  })
})
