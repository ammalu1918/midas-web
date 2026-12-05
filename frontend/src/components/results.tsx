import type { NameResult, NewsStatus } from '../api/client'

const NEWS_BADGE: Record<NewsStatus, string | null> = {
  used: null,
  none: 'No news found',
  not_used: 'News not used',
  unknown: 'News status unknown',
}

export function Badges({
  skipped,
  news,
  unconfirmed = false,
  lowEvidence,
}: {
  skipped: boolean
  news: NewsStatus
  unconfirmed?: boolean
  lowEvidence?: string | null
}) {
  const labels = [
    skipped ? 'Skipped' : null,
    NEWS_BADGE[news],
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

export const score = (value: number | null) => (value === null ? '–' : value.toFixed(2))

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
