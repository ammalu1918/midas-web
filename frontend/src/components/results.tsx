import type { NameResult, NewsReason, NewsStatus } from '../api/client'

const NEWS_BADGE: Record<NewsStatus, string | null> = {
  used: null,
  none: 'No news found',
  not_used: 'News not used',
  unknown: 'News status unknown',
}

const NEWS_REASON: Record<NewsReason, string> = {
  disabled: 'disabled for this method',
  no_items: 'no items',
  fetch_failure: 'the news fetch failed',
}

export function Badges({
  skipped,
  news,
  newsReason,
  unconfirmed = false,
  lowEvidence,
  unstable = false,
  nearThreshold = false,
}: {
  skipped: boolean
  /** Left out where the report reads no news at all, as momentum does. */
  news?: NewsStatus
  newsReason?: NewsReason | null
  unconfirmed?: boolean
  lowEvidence?: string | null
  unstable?: boolean
  nearThreshold?: boolean
}) {
  const labels = [
    skipped ? 'Skipped' : null,
    unstable ? 'Unstable' : null,
    nearThreshold ? 'Near threshold' : null,
    news ? (newsReason && news !== 'used' ? `News not used: ${NEWS_REASON[newsReason]}` : NEWS_BADGE[news]) : null,
    unconfirmed ? 'Unconfirmed news' : null,
    lowEvidence ? `Low evidence: ${lowEvidence}` : null,
  ].filter((l): l is string => l !== null)
  return (
    <>
      {labels.map((label) => (
        <span className="badge" key={label}>
          {label}
        </span>
      ))}
    </>
  )
}

/** The strategies that rank and call by fixed rules, with no model and no news. */
const RULES: Record<string, { name: string; rank: string }> = {
  momentum: { name: 'momentum', rank: 'Momentum rank' },
  long_term_value: { name: 'earnings-yield screen', rank: 'Value rank' },
}

export const rules = (mode: string | undefined) => (mode ? RULES[mode] : undefined)

export const reportName = (
  mode: string | undefined,
  shortlist: number | null,
  team: boolean | null,
  model = '',
  analyst = '',
) => {
  const strategy = rules(mode)
  const models = model || analyst ? ` [${[model, analyst && `analysts ${analyst}`].filter(Boolean).join(', ')}]` : ''
  return `Weekly ${strategy ? `${strategy.name} ` : ''}top ${shortlist ?? 10}${team ? ' (agent team)' : ''}${models}`
}

/** What the mode's backtest found (midas docs/validation); the agent's report carries the figures. */
const BACKTEST: Record<string, string> = {
  momentum:
    'Backtest passed, but the evidence is modest: momentum met its backtest rule (2022-12 to 2026-08). These are rules, not forecasts.',
  'earnings-yield screen':
    'Not validated: the earnings-yield screen failed its backtest. Do not rely on these calls.',
}

export const notValidated = (name: string) =>
  BACKTEST[name] ?? `Not validated: ${name} has no passing backtest. Do not rely on these calls.`

export const score = (value: number | null) => (value === null ? '–' : value.toFixed(2))

/** The runs behind a score, e.g. "0.15, 0.25, 0.20 (spread 0.10)"; empty for older reports. */
export const runScores = (name: NameResult) =>
  name.scores && name.scores.length > 1
    ? `${name.scores.map((s) => s.toFixed(2)).join(', ')} (spread ${(name.spread ?? 0).toFixed(2)})`
    : ''

export const hasUnconfirmed = (name: NameResult) => (name.data.news.unconfirmed?.length ?? 0) > 0

const isWebLink = (url: string) => /^https?:\/\//i.test(url)

/** The headlines the agent withheld from its models for one name. */
export function UnconfirmedHeadlines({ news }: { news: NameResult['data']['news'] }) {
  const omitted = news.unconfirmed_omitted ?? 0
  return (
    <ul className="headlines">
      {(news.unconfirmed ?? []).map((h, i) => (
        <li key={`${i}-${h.title}`}>
          {isWebLink(h.url) ? (
            <a href={h.url} target="_blank" rel="noopener noreferrer">
              {h.title}
            </a>
          ) : (
            h.title
          )}
          <small>
            Unconfirmed, not used. {h.publisher || 'Unknown publisher'}, {h.available_at}
            {h.claims.length > 0 && `. Claim: ${h.claims.map((c) => c.replaceAll('_', ' ')).join(', ')}`}
          </small>
        </li>
      ))}
      {omitted > 0 && <li>{omitted} older unconfirmed headlines are not listed.</li>}
    </ul>
  )
}

export const UNCONFIRMED_NOTE =
  'Serious claims that a second publisher had not made. The agent gave them to no model; they may be wrong.'
