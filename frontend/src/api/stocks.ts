import { apiGet, apiPost, request } from './http'
import type { Action, JobKind, Mode, NameResult, NewsStatus } from './reports'

export interface StockEntry {
  report_id: string
  kind: JobKind
  as_of: string
  completed_at: string
  shortlist: number | null
  team: boolean
  mode?: Mode
  status: 'researched' | 'skipped'
  skip_reason: string | null
  action: Action | null
  score: number | null
  news: NewsStatus
  unconfirmed: number
}

export interface StockHistory {
  symbol: string
  entries: StockEntry[]
  latest: { as_of: string; report_id: string; mode?: Mode; name: NameResult } | null
}

export interface Watched {
  symbol: string
  latest: { id: string; completed_at: string } | null
}

export interface Watchlist {
  symbols: Watched[]
  limit: number
}

export interface StockPrices {
  configured: boolean
  symbol: string
  closes: { date: string; close: number }[]
  /** The latest session's delayed price, when it is newer than the closes. */
  latest?: { date: string; price: number; closed?: boolean } | null
  stale: boolean
  problem: 'rate_limited' | 'unavailable' | null
}

export const getStockPrices = (symbol: string, years = 1) =>
  apiGet<StockPrices>(`/api/stocks/${encodeURIComponent(symbol)}/prices${years > 1 ? `?years=${years}` : ''}`)

export const getStock = (symbol: string) => apiGet<StockHistory>(`/api/stocks/${encodeURIComponent(symbol)}`)

export const getWatchlist = () => apiGet<Watchlist>('/api/watchlist')

/** Latest prices, about 15 minutes late; a symbol without one is left out. */
export const getWatchlistQuotes = () => apiGet<{ quotes: Record<string, { price: number; change_pct: number }> }>('/api/watchlist/quotes')

export const addToWatchlist = (symbol: string) => apiPost<Watchlist>('/api/watchlist', { symbol })

export const removeFromWatchlist = (symbol: string) =>
  request<void>(`/api/watchlist/${encodeURIComponent(symbol)}`, 'DELETE')
