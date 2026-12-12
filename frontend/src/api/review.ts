import { apiGet } from './http'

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
