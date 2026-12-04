import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { getStock } from '../api/client'
import type { NameResult, StockEntry, StockHistory } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { Badges, hasUnconfirmed, score, UNCONFIRMED_NOTE, UnconfirmedHeadlines } from '../components/results'

const source = (e: StockEntry) =>
  e.kind === 'weekly' ? `Weekly top ${e.shortlist ?? 10}${e.team ? ' (agent team)' : ''}` : 'Your ticker report'

/** Small values keep their significant digits: a cited 0.000042 must not read as 0. */
const figure = (value: number | null) =>
  value === null
    ? '–'
    : value.toLocaleString(undefined, Math.abs(value) < 1 ? { maximumSignificantDigits: 4 } : { maximumFractionDigits: 4 })

function Latest({ asOf, name }: { asOf: string; name: NameResult }) {
  return (
    <div className="card">
      <h2>Latest research, as of {asOf}</h2>
      <p>
        {name.action ?? 'No call'}, score {score(name.score)}
      </p>
      <Badges skipped={false} news={name.data.news.status} unconfirmed={hasUnconfirmed(name)} />
      {[
        ['Reason', name.reason],
        ['Bull case', name.bull_case],
        ['Bear case', name.bear_case],
      ].map(
        ([label, text]) =>
          text && (
            <div key={label}>
              <h3>{label}</h3>
              <p className="prose">{text}</p>
            </div>
          ),
      )}
      {hasUnconfirmed(name) && (
        <>
          <h3>Unconfirmed headlines</h3>
          <p className="muted">{UNCONFIRMED_NOTE}</p>
          <UnconfirmedHeadlines news={name.data.news} />
        </>
      )}
      <h3>Cited figures</h3>
      {name.citations.length === 0 ? (
        <p className="muted">No figures were cited.</p>
      ) : (
        <>
          <div className="table-scroll" role="group" aria-label="Cited figures table" tabIndex={0}>
            <table className="figures">
              <thead>
                <tr>
                  <th scope="col">Metric</th>
                  <th scope="col">Value</th>
                  <th scope="col">Period</th>
                  <th scope="col">Available</th>
                  <th scope="col">Source</th>
                </tr>
              </thead>
              <tbody>
                {name.citations.map((c, i) => (
                  <tr key={`${i}-${c.metric}`}>
                    <th scope="row">{c.metric}</th>
                    <td>{figure(c.value)}</td>
                    <td>{c.period_date ?? '–'}</td>
                    <td>{c.available_at}</td>
                    <td>{c.source_id}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="muted">
            The agent checks each metric and value against its data. Dates, sources and news claims are not checked.
          </p>
        </>
      )}
    </div>
  )
}

/** One symbol across the saved reports this user may see. Opening it never starts a report. */
export default function Stock({ symbol }: { symbol: string }) {
  const { handleApiError } = useAuth()
  const [history, setHistory] = useState<StockHistory | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let current = true
    getStock(symbol).then(
      (found) => {
        if (current) setHistory(found)
      },
      (err: unknown) => {
        handleApiError(err)
        if (current) setError(err instanceof Error && err.message ? err.message : 'Something went wrong. Please try again.')
      },
    )
    return () => {
      current = false
    }
  }, [symbol, handleApiError])

  const shown = history?.symbol ?? symbol.toUpperCase()

  return (
    <section className="page stock">
      <h1>{shown}</h1>
      {error && <p role="alert">{error}</p>}
      <div className="card" hidden={error !== null}>
        <h2>History</h2>
        <p className="muted">Research only, not investment advice.</p>
        {history === null ? (
          !error && <p className="muted">Loading…</p>
        ) : history.entries.length === 0 ? (
          <p className="muted empty">No saved report you can see covers {shown} yet.</p>
        ) : (
          <div className="table-scroll" role="group" aria-label="History table" tabIndex={0}>
            <table className="ranked">
              <thead>
                <tr>
                  <th scope="col">As of</th>
                  <th scope="col">Report</th>
                  <th scope="col">Action</th>
                  <th scope="col">Score</th>
                </tr>
              </thead>
              <tbody>
                {history.entries.map((e) => (
                  <tr key={e.report_id}>
                    <th scope="row">{e.as_of}</th>
                    <td className="reason">
                      {source(e)}
                      {e.skip_reason && <div>{e.skip_reason}</div>}
                      <div>
                        <Badges skipped={e.status === 'skipped'} news={e.news} unconfirmed={e.unconfirmed > 0} />
                      </div>
                    </td>
                    <td>{e.action ?? 'No call'}</td>
                    <td>{score(e.score)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Link className="button" to={`/ticker?symbol=${encodeURIComponent(shown)}`}>
          Analyze {shown}
        </Link>
      </div>
      {history?.latest && <Latest asOf={history.latest.as_of} name={history.latest.name} />}
    </section>
  )
}
