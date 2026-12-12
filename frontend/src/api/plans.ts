import { apiGet, apiPost } from './http'

export interface DayPlan {
  day: string
  /** The end of the newest bar, Eastern time; null before the open. */
  as_of: string | null
  names: number
  missing: number
  limits: { account: number; risk_per_trade: number; daily_loss_limit: number }
  watchlist: { ticker: string; price: number; gap: number }[]
  plans: {
    rule: string
    ticker: string
    valid_from: string
    valid_until: string
    entry_low: number
    entry_high: number
    stop: number
    target: number
    time_exit: string
    shares: number
    blocked: string | null
    status: 'waiting' | 'not filled' | 'open' | 'stop' | 'target' | 'time'
    return: number | null
    last: number
  }[]
}

/** An index core plus a capped momentum part of the paper portfolio. */
export interface CorePlan {
  active: number
  /** The date of the momentum report followed; null when there is none. */
  as_of: string | null
  stale: boolean
  total: number | null
  rows: {
    symbol: string
    part: 'core' | 'momentum' | 'off the list'
    price: number
    value: number
    target: number
    action: 'buy' | 'sell' | null
    quantity: number
  }[]
  /** Symbols an auto trade is working on, which the plan does not touch. */
  left_alone: string[]
}

export const getCorePlan = (active: number) => apiGet<CorePlan>(`/api/plan?active=${active}`)

export const applyCorePlan = (active: number) => apiPost<void>('/api/plan/apply', { active })

/** What moved last week and what is scheduled. Changes are percent unless said otherwise. */
export interface Outlook {
  configured: boolean
  events: { day: string; name: string }[]
  /** The saved event dates end within the span shown. */
  events_short: boolean
  market: {
    week_to: string | null
    spy: number | null
    dollar: number | null
    /** Changes in percentage points. */
    yields: { as_of: string; rates: { name: string; value: number; change: number }[] } | null
    inflation: { month: string; all: number; core: number } | null
    breadth: { up: number; down: number } | null
    sectors: { symbol: string; name: string; change: number | null }[]
  } | null
  holdings: {
    symbol: string
    price: number | null
    stop: number | null
    target: number | null
    at_risk: number | null
    value: number | null
    headlines: { title: string; url: string; day: string }[]
  }[]
  picks: { as_of: string; symbols: string[] } | null
}

export const getOutlook = () => apiGet<Outlook>('/api/outlook')

export const getDayPlan = (day: string) => apiGet<DayPlan>(`/api/day-plan?day=${encodeURIComponent(day || 'latest')}`)

export interface PlanLogEntry {
  logged_at: string
  ticker: string
  rule: string
  status: string
  return: number | null
  plan_time: string | null
  first_bar_after: string
}

/** Every plan the app saw that day and each change of its outcome, oldest first. */
export const getDayPlanLog = (day: string) =>
  apiGet<{ day: string; entries: PlanLogEntry[] }>(`/api/day-plan/log?day=${encodeURIComponent(day)}`)
