import { apiGet } from './http'

export interface Quote {
  symbol: string
  price: number
  change_pct: number
}

export interface MarketOverview {
  configured: boolean
  /** When the data is from; null when there is none. */
  as_of: string | null
  /** True when the prices are the session's official closes. */
  closed?: boolean
  /** `change` is in dollars of the ETF. */
  indices: (Quote & { name: string; change: number })[]
  gainers: Quote[]
  losers: Quote[]
  /** True when the last refresh failed. */
  stale: boolean
}

export const getMarket = () => apiGet<MarketOverview>('/api/market')
