import { apiGet } from './http'

export interface WeekResult {
  as_of: string
  report_id: string
  status: 'complete' | 'incomplete' | 'pending' | 'no_picks'
  start: string | null
  end: string | null
  pick_return: number | null
  spy_return: number | null
  difference: number | null
  picks: { symbol: string; weight: number; entry_date: string; return: number | null }[]
}

export interface TrackRecord {
  configured: boolean
  weeks: WeekResult[]
  problem: 'rate_limited' | 'unavailable' | null
}

export const getTrackRecord = () => apiGet<TrackRecord>('/api/track-record')

/** Saved momentum top 10s, each measured five trading days on. */
export const getMomentumWeek = () => apiGet<TrackRecord>('/api/momentum-week')
