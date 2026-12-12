import { apiGet, apiPost, request } from './http'

export type JobKind = 'weekly' | 'ticker'

export type JobStatus = 'queued' | 'running' | 'completed' | 'rejected' | 'failed' | 'canceled'

export interface Report {
  markdown: string
}

export interface Job {
  id: string
  kind: JobKind
  status: JobStatus
  message?: string
  report?: Report
}

export interface SavedSummary {
  id: string
  kind: JobKind
  symbol: string | null
  as_of: string | null
  completed_at: string
  /** Buy symbols; null when the agent sent no order data. */
  picks: string[] | null
  /** Weekly settings; null for ticker reports. */
  shortlist: number | null
  mode?: Mode
  team: boolean | null
  /** The models the run named; empty or absent: the agent's own. */
  model?: string
  analyst_model?: string
  deletable: boolean
}

export interface SavedReport extends SavedSummary {
  markdown: string
}

export type Action = 'Buy' | 'Hold' | 'Sell'

export type NewsStatus = 'used' | 'none' | 'not_used' | 'unknown'

export type NewsReason = 'disabled' | 'no_items' | 'fetch_failure'

export interface CitedFigure {
  source_id: string
  metric: string
  value: number | null
  period_date: string | null
  available_at: string
}

export interface Headline {
  title: string
  publisher: string
  url: string
  available_at: string
  claims: string[]
}

export interface Plan {
  buy_date: string
  review_date: string
  /** Null in earnings-yield screen reports made before it set a stop-loss. */
  stop: number | null
  exit_reasons: string[]
}

export interface NameResult {
  ticker: string
  status: 'researched' | 'skipped'
  skip_reason: string | null
  action: Action | null
  score: number | null
  reason: string | null
  weight?: number
  /** The last close the call was made on, and its date. */
  price?: number | null
  price_date?: string | null
  stop_loss?: number | null
  target?: number | null
  /** The rules-based plan of a Buy from a rule-based strategy. */
  plan?: Plan | null
  /** These four are absent in reports saved before the agent sent them. */
  screen_rank?: number | null
  sector?: string | null
  stop_distance?: number | null
  low_evidence?: string | null
  /** Each run's score (`score` is their median) and how far they differ; absent in older reports. */
  scores?: number[]
  spread?: number | null
  near_threshold?: boolean
  unstable?: boolean
  bull_case: string | null
  bear_case: string | null
  citations: CitedFigure[]
  /** `unconfirmed` is absent in reports saved before headlines were listed. */
  data: { news: { status: NewsStatus; reason?: NewsReason | null; unconfirmed?: Headline[]; unconfirmed_omitted?: number } }
}

export interface ScoreChange {
  ticker: string
  from: Action | 'Skipped' | 'No call'
  to: Action | 'Skipped' | 'No call'
  score_from: number | null
  score_to: number | null
}

export type Changes =
  | { status: 'no_earlier_week' }
  | { status: 'earlier_week_not_ranked'; as_of: string }
  | { status: 'compared'; as_of: string; new: string[]; dropped: string[]; actions: ScoreChange[]; moves: ScoreChange[] }

/** A screened name the agent did not research. */
export interface Excluded {
  ticker: string
  sector: string
  screen_rank: number
  reason: string
}

export type Decisions =
  | { available: false }
  | { available: true; as_of: string; mode?: Mode; weekly: boolean; names: NameResult[]; excluded: Excluded[]; unsupported?: string[]; changes: Changes | null }

export type Mode = 'balanced' | 'momentum' | 'long_term_value'

export interface WeeklySettings {
  shortlist: number
  team: boolean
  /** Absent means balanced, as in settings remembered before there were modes. */
  mode?: Mode
  /** Absent means the agent's own model; see `getModels`. */
  model?: string
  analyst_model?: string
}

export interface ModelChoices {
  /** Empty when the agent offers no choice. */
  allowed: string[]
  default: string
  /** Empty: the agent runs no cheaper analyst tier unless asked. */
  default_analyst: string
}

export const getModels = () => apiGet<ModelChoices>('/api/models')

export const DEFAULT_WEEKLY: WeeklySettings = { shortlist: 10, team: false }

export const MAX_SHORTLIST = 20

export const startWeeklyReport = (settings: WeeklySettings = DEFAULT_WEEKLY) =>
  apiPost<Job>('/api/reports/weekly', settings)

export const startTickerReport = (ticker: string) =>
  apiPost<Job>('/api/reports/ticker', { ticker })

export const getJob = (id: string) => apiGet<Job>(`/api/jobs/${encodeURIComponent(id)}`)

export const listReports = () => apiGet<{ reports: SavedSummary[] }>('/api/reports')

export const getReport = (id: string) => apiGet<SavedReport>(`/api/reports/${encodeURIComponent(id)}`)

export const deleteReport = (id: string) =>
  request<void>(`/api/reports/${encodeURIComponent(id)}`, 'DELETE')

export const getDecisions = (reportId: string) =>
  apiGet<Decisions>(`/api/reports/${encodeURIComponent(reportId)}/decisions`)
