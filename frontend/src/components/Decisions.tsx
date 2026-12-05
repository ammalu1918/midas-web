import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { getDecisions } from '../api/client'
import type { Changes, Decisions as Result, ScoreChange } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { PriceCard } from './PriceChart'
import { Badges, hasUnconfirmed, score, UNCONFIRMED_NOTE, UnconfirmedHeadlines } from './results'

const Stock = ({ ticker }: { ticker: string }) => <Link to={`/stocks/${encodeURIComponent(ticker)}`}>{ticker}</Link>

const names = (tickers: string[]) =>
  tickers.length === 0
    ? 'none'
    : tickers.map((t, i) => (
        <span key={t}>
          {i > 0 && ', '}
          <Stock ticker={t} />
        </span>
      ))

const moves = (list: ScoreChange[], actions: boolean) => (
  <ul>
    {list.map((c) => (
      <li key={c.ticker}>
        <Stock ticker={c.ticker} />
        {actions ? `: ${c.from} to ${c.to}` : ''} (score {score(c.score_from)} to {score(c.score_to)})
      </li>
    ))}
  </ul>
)

function SinceLastWeek({ changes }: { changes: Changes }) {
  if (changes.status === 'no_earlier_week') {
    return <p className="muted">There is nothing to compare with: no earlier week has a report with these settings.</p>
  }
  if (changes.status === 'earlier_week_not_ranked') {
    return (
      <p className="muted">
        There is nothing to compare with: the report for the week of {changes.as_of} has no ranked results.
      </p>
    )
  }
  return (
    <dl className="changes">
      <dt>New names</dt>
      <dd>{names(changes.new)}</dd>
      <dt>Dropped names</dt>
      <dd>{names(changes.dropped)}</dd>
      <dt>Action changes</dt>
      <dd>{changes.actions.length ? moves(changes.actions, true) : 'none'}</dd>
      <dt>Score moves</dt>
      <dd>{changes.moves.length ? moves(changes.moves, false) : 'none'}</dd>
    </dl>
  )
}

/** The ranked view of a saved report. Give it a `key` of the report id. */
export default function Decisions({ reportId }: { reportId: string }) {
  const { handleApiError } = useAuth()
  const [result, setResult] = useState<Result | 'failed' | null>(null)

  useEffect(() => {
    let current = true
    getDecisions(reportId).then(
      (found) => {
        if (current) setResult(found)
      },
      (err: unknown) => {
        handleApiError(err)
        if (current) setResult('failed')
      },
    )
    return () => {
      current = false
    }
  }, [reportId, handleApiError])

  if (result === null) return <p className="muted">Loading ranked results…</p>
  if (result === 'failed') return <p className="muted">Ranked results could not be loaded.</p>
  if (!result.available) return <p className="muted">Ranked results are not available for this report.</p>

  return (
    <section className="decisions" aria-label="Ranked results">
      <h2>Ranked results</h2>
      <p className="muted">As of {result.as_of}. Research only, not investment advice.</p>
      <div className="table-scroll" role="group" aria-label="Ranked table" tabIndex={0}>
        <table className="ranked">
          <thead>
            <tr>
              <th scope="col">Name</th>
              <th scope="col">Action</th>
              <th scope="col">Score</th>
              <th scope="col">Reason</th>
            </tr>
          </thead>
          <tbody>
            {result.names.map((n) => (
              <tr key={n.ticker}>
                <th scope="row">
                  <Stock ticker={n.ticker} />
                </th>
                <td>{n.action ?? 'No call'}</td>
                <td>{score(n.score)}</td>
                <td className="reason">
                  {(n.status === 'skipped' ? n.skip_reason : n.reason) ?? ''}
                  <div>
                    <Badges skipped={n.status === 'skipped'} news={n.data.news.status} unconfirmed={hasUnconfirmed(n)} />
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="price-grid">
        {result.names.map((n) => (
          <PriceCard key={n.ticker} symbol={n.ticker} asOf={result.as_of} />
        ))}
      </div>
      {result.names.some(hasUnconfirmed) && (
        <>
          <h3>Unconfirmed headlines</h3>
          <p className="muted">{UNCONFIRMED_NOTE}</p>
          {result.names.filter(hasUnconfirmed).map((n) => (
            <details key={n.ticker}>
              <summary>
                {n.ticker}: {n.data.news.unconfirmed?.length} unconfirmed
              </summary>
              <UnconfirmedHeadlines news={n.data.news} />
            </details>
          ))}
        </>
      )}
      {result.changes && (
        <>
          <h3>
            What changed
            {result.changes.status === 'compared' ? ` since the week of ${result.changes.as_of}` : ''}
          </h3>
          <SinceLastWeek changes={result.changes} />
        </>
      )}
    </section>
  )
}
