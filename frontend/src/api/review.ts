import { apiGet, apiPost } from './http'

/** The weekly review: changes since last week, a card for each Buy, alerts and the holdings check. */
export interface ReviewCard {
  symbol: string
  action: string | null
  score: number | null
  price: number | null
  price_date: string | null
  sector: string | null
  reason: string | null
  /** The last 21 sessions against SPY over the same days; null when prices are missing. */
  month: { from: string; to: string; return: number; spy: number } | null
  bull: string | null
  bear: string | null
  /** False: nothing stored backs the claims, so they are shown as unverified. */
  verified: boolean
  evidence: { source_id: string; metric: string; value: number | null; period_date: string | null; available_at: string }[]
  plan: {
    stop: number | null
    target: number | null
    buy_date: string | null
    review_date: string | null
    exits: string[]
    note: string
  } | null
  flags: string[]
}

export interface Review {
  disclosure: string
  as_of: string | null
  validated: boolean | null
  changes: {
    previous: string | null
    added: { symbol: string; was: string | null }[]
    dropped: { symbol: string; now: string | null; reason: string | null }[]
    labels: { symbol: string; was: string | null; now: string | null; reason: string | null }[]
    scores: { symbol: string; was: number; now: number }[]
    flags: { symbol: string; flags: string[] }[]
  } | null
  buys: number
  cards: ReviewCard[]
  alerts: { kind: 'stop' | 'review' | 'thesis' | 'data gap'; symbol: string; text: string }[]
  holdings: {
    total: number
    concentration: string[]
    /** The loss if every holding is sold at its own stop; holdings without a stop are left out. */
    stop_risk: { amount: number; share: number; limit: number; missing: string[] } | null
    sectors: { sector: string; value: number; share: number }[]
    rows: {
      symbol: string
      value: number
      price: number | null
      covered: boolean
      label: string | null
      score: number | null
      stop: number | null
      review_date: string | null
      flags: string[]
      share: number | null
    }[]
  }
}

export const getReview = () => apiGet<Review>('/api/review')

/** One name's range of ordinary outcomes over 21 sessions. Returns are fractions. */
export interface MonthlyOutlook {
  as_of: string
  method: string
  band: { p5: number; p16: number; p84: number; p95: number }
  volatility: Record<string, number>
  base: {
    months: number
    from: string
    to: string
    up: number
    mean: number
    median: number
    typical_drawdown: number
    worst_drawdown: number
    worst_month: number
  }
  flags: string[]
  label: string
}

export interface OutlookCalibration {
  months: number
  share68: number | null
  share90: number | null
  names: Record<string, { months: number; in68: number; in90: number }>
  needed: number
  probabilities: boolean
  note: string
}

export interface MonthlyOutlooks {
  configured: boolean
  label: string
  outlooks: Record<string, MonthlyOutlook>
  calibration: OutlookCalibration | null
}

export const getMonthlyOutlook = () => apiGet<MonthlyOutlooks>('/api/monthly-outlook')

export interface ScenarioCase {
  driver: string
  evidence: string[]
  catalysts: string[]
  confirms: string[]
  invalidates: string[]
}

/** Text the agent wrote from the inputs it was sent; every number and evidence id was checked. */
export interface StoredScenario {
  symbol?: string
  as_of: string
  unstable: boolean
  written?: boolean
  body: {
    scenarios: { bull: ScenarioCase; base: ScenarioCase; bear: ScenarioCase; assumptions?: string[]; data_gaps?: string[] }
    inputs: { evidence: { id: string; text: string }[]; catalysts: { id: string; text: string }[] }
    passed: number | null
    runs: number | null
  }
}

export const getScenarios = () => apiGet<{ scenarios: Record<string, StoredScenario> }>('/api/monthly-outlook/scenarios')
export const writeScenarios = (symbol: string) =>
  apiPost<StoredScenario>(`/api/monthly-outlook/${encodeURIComponent(symbol)}/scenarios`)

/** The next-month list from a model that failed its test: always shown as not validated. */
export interface Prediction {
  as_of: string
  made: string
  validated: false
  label: string
  picks: { rank: number; ticker: string; score: number; stop_pct: number; price: number | null; buy_at: number | null; sell_at: number | null; stop_at: number | null }[]
  rules: { buy?: string; stop?: string; rank?: string; time?: string }
  study: { result?: string; cohorts?: number; needed_t?: number; t_28_days?: number; t_timing_rules?: number }
}

export const getPrediction = () => apiGet<Prediction>('/api/prediction')
