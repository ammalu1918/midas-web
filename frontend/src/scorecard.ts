import type { WeekResult } from './api/client'

/** The weeks that are measured, as a record: every Buy counted, wins and losses both. */
export const MIN_WEEKS = 26

export interface Scorecard {
  weeks: number
  buys: number
  /** Weeks the picks beat SPY. */
  beat: number
  average: number | null
  /** Average of picks minus SPY per week, and the week the picks trailed SPY by most. */
  lead: number | null
  worstLag: number | null
  spy: number | null
  /** Per Buy, against zero. */
  winRate: number | null
  averageWin: number | null
  averageLoss: number | null
  tooShort: boolean
}

const mean = (xs: number[]) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null)

export function scorecard(weeks: WeekResult[]): Scorecard {
  const done = weeks.filter((w) => w.status === 'complete' && w.pick_return !== null && w.spy_return !== null)
  const returns = done.flatMap((w) => w.picks.map((p) => p.return).filter((r): r is number => r !== null))
  const gaps = done.map((w) => (w.pick_return as number) - (w.spy_return as number))
  return {
    weeks: done.length,
    buys: returns.length,
    beat: done.filter((w) => (w.pick_return as number) > (w.spy_return as number)).length,
    average: mean(done.map((w) => w.pick_return as number)),
    lead: mean(gaps),
    worstLag: gaps.length ? Math.min(...gaps) : null,
    spy: mean(done.map((w) => w.spy_return as number)),
    winRate: returns.length ? returns.filter((r) => r > 0).length / returns.length : null,
    averageWin: mean(returns.filter((r) => r > 0)),
    averageLoss: mean(returns.filter((r) => r <= 0)),
    tooShort: done.length < MIN_WEEKS,
  }
}
