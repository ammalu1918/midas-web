import { apiDelete, apiGet, apiPost, apiPut } from './http'
import type { DayPlan } from './plans'

export interface PaperEntry {
  id: number
  kind: 'deposit' | 'withdraw' | 'buy' | 'sell'
  day: string
  symbol: string | null
  quantity: number
  price: number
  /** Why the app made the entry: 'stop loss' or 'target'. */
  note?: string
}

export interface PaperAccount {
  cash: number
  deposited: number
  value: number | null
  spy_value: number | null
  holdings: { symbol: string; quantity: number; cost: number; price: number | null; value: number | null; gain: number | null; stop?: number | null; target?: number | null }[]
  sales: { symbol: string; quantity: number; bought: string; sold: string; proceeds: number; cost: number; gain: number; long_term: boolean; wash: boolean }[]
  entries: PaperEntry[]
}

export type NewPaperEntry = Omit<PaperEntry, 'id'>

export const getPaper = () => apiGet<PaperAccount>('/api/paper')

export const getPaperQuote = (symbol: string) => apiGet<{ price: number | null }>(`/api/paper/quote/${encodeURIComponent(symbol)}`)

export const addPaperEntry = (entry: NewPaperEntry) => apiPost<void>('/api/paper/entries', entry)

export const editPaperEntry = (id: number, entry: NewPaperEntry) => apiPut<void>(`/api/paper/entries/${id}`, entry)

export const setPaperLevel = (symbol: string, stop: number | null, target: number | null) =>
  apiPut<void>(`/api/paper/levels/${encodeURIComponent(symbol)}`, { stop, target })

export const deletePaperEntry = (id: number) => apiDelete<void>(`/api/paper/entries/${id}`)

/** A day plan the app buys and sells by itself, in pretend money. */
export interface AutoTrade {
  id: number
  symbol: string
  day: string
  rule: string
  status: 'waiting' | 'bought' | 'closed' | 'missed' | 'refused' | 'cancelled'
  note: string
}

export const getAutoTrades = () => apiGet<{ trades: AutoTrade[] }>('/api/paper/auto')

export const startAutoTrade = (
  plan: { ticker: string; day: string } & Pick<
    DayPlan['plans'][number],
    'rule' | 'entry_low' | 'entry_high' | 'stop' | 'target' | 'shares' | 'valid_from' | 'valid_until' | 'time_exit'
  >,
) => apiPost<void>('/api/paper/auto', plan)

export const stopAutoTrade = (id: number) => apiDelete<void>(`/api/paper/auto/${id}`)
