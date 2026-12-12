export class ApiError extends Error {
  readonly code: string
  readonly status: number
  /** The request path that failed, when known. */
  readonly path?: string

  constructor(code: string, message: string, status: number, path?: string) {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.status = status
    this.path = path
  }
}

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

export interface Me {
  email: string
  is_admin: boolean
}

async function request<T>(path: string, method: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {}
  if (method !== 'GET') headers['X-Requested-With'] = 'midas-web'
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const res = await fetch(path, {
    method,
    headers,
    credentials: 'same-origin',
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!res.ok) {
    let code = 'unknown'
    let message = res.statusText || 'Request failed'
    try {
      const data = (await res.json()) as { error?: { code?: string; message?: string } }
      if (data.error) {
        code = data.error.code ?? code
        message = data.error.message ?? message
      }
    } catch {
      // non-JSON error body: keep defaults
    }
    throw new ApiError(code, message, res.status, path)
  }
  if (res.status === 204) return undefined as T
  const text = await res.text()
  return (text ? JSON.parse(text) : undefined) as T
}

export const apiGet = <T>(path: string) => request<T>(path, 'GET')
export const apiPost = <T>(path: string, body?: unknown) => request<T>(path, 'POST', body)
export const apiPut = <T>(path: string, body?: unknown) => request<T>(path, 'PUT', body)
export const apiDelete = <T>(path: string) => request<T>(path, 'DELETE')

export const getMe = () => apiGet<Me>('/api/me')
export const logout = () => apiPost<void>('/auth/logout')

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
export const getTrackRecord = () => apiGet<TrackRecord>('/api/track-record')
/** Saved momentum top 10s, each measured five trading days on. */
export const getMomentumWeek = () => apiGet<TrackRecord>('/api/momentum-week')

export interface TokenUsage {
  model: string
  calls: number
  input_tokens: number
  cache_write_tokens: number
  cache_read_tokens: number
  output_tokens: number
  /** A list-price estimate; null where the agent has no price for the model. */
  cost_usd: number | null
}

export interface UsageReport {
  id: string
  kind: 'weekly' | 'ticker'
  symbol: string | null
  mode: Mode
  shortlist: number | null
  team: boolean | null
  as_of: string | null
  completed_at: string
  mine: boolean
  /** Null where nothing was counted, as for reports made before counting. */
  usage: TokenUsage | null
}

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

export const getTokenUsage = () => apiGet<{ reports: UsageReport[] }>('/api/token-usage')

export interface AllowedUser {
  email: string
  is_admin: boolean
}

export interface AuditEntry {
  id: number
  actor: string
  action: 'add' | 'remove' | 'grant_admin' | 'revoke_admin'
  target: string
  at: string
}

export const getAdminUsers = () => apiGet<{ users: AllowedUser[] }>('/api/admin/users')
export const addAdminUser = (email: string, is_admin: boolean) =>
  apiPost<AllowedUser>('/api/admin/users', { email, is_admin })
export const removeAdminUser = (email: string) =>
  apiDelete<{ email: string }>(`/api/admin/users/${encodeURIComponent(email)}`)
export const setUserAdmin = (email: string, is_admin: boolean) =>
  apiPut<AllowedUser>(`/api/admin/users/${encodeURIComponent(email)}/admin`, { is_admin })
export const getAudit = () => apiGet<{ entries: AuditEntry[] }>('/api/admin/audit')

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
