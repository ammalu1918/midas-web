import type { NewsStatus } from '../api/client'

const NEWS_BADGE: Record<NewsStatus, string | null> = {
  used: null,
  none: 'No news found',
  not_used: 'News not used',
  unknown: 'News status unknown',
}

export function Badges({ skipped, news }: { skipped: boolean; news: NewsStatus }) {
  const labels = [skipped ? 'Skipped' : null, NEWS_BADGE[news]].filter((l): l is string => l !== null)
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
