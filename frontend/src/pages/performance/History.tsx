import { useCallback, useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { deleteReport, getReport, listReports } from '../../api/client'
import type { SavedReport, SavedSummary } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'
import Decisions from '../../components/Decisions'
import Report from '../../components/Report'
import { reportName } from '../../components/results'

const title = (r: SavedSummary) =>
  r.kind === 'weekly'
    ? `${reportName(r.mode, r.shortlist, r.team, r.model, r.analyst_model)}, as of ${r.as_of ?? 'unknown'}`
    : `${r.symbol ?? 'Ticker'} analysis`

const saved = (r: SavedSummary) => new Date(r.completed_at).toLocaleString()

/** Older first: by the week reported on, then by when it was saved. */
const byAge = (a: SavedSummary, b: SavedSummary) =>
  (a.as_of ?? '').localeCompare(b.as_of ?? '') || Date.parse(a.completed_at) - Date.parse(b.completed_at)

function Changes({ older, newer }: { older: SavedReport; newer: SavedReport }) {
  if (!older.picks || !newer.picks) {
    return <p className="muted">Picks are not recorded for one of these reports, so changes cannot be listed.</p>
  }
  const missing = (from: string[], other: string[]) => from.filter((s) => !other.includes(s)).join(', ') || 'none'
  return (
    <dl>
      <dt>Added</dt>
      <dd>{missing(newer.picks, older.picks)}</dd>
      <dt>Dropped</dt>
      <dd>{missing(older.picks, newer.picks)}</dd>
    </dl>
  )
}

export default function History({ embedded = false }: { embedded?: boolean }) {
  const { handleApiError } = useAuth()
  const [reports, setReports] = useState<SavedSummary[] | null>(null)
  const [chosen, setChosen] = useState<string[]>([])
  const [shown, setShown] = useState<SavedReport[]>([])
  const [error, setError] = useState<string | null>(null)

  const fail = useCallback(
    (err: unknown) => {
      handleApiError(err)
      setError(err instanceof Error && err.message ? err.message : 'Something went wrong. Please try again.')
    },
    [handleApiError],
  )

  useEffect(() => {
    listReports().then((r) => setReports(r.reports), fail)
  }, [fail])

  const opening = useRef(0) // only the latest "open" may change what is shown
  const deleted = useRef(new Set<string>())
  const heading = useRef<HTMLHeadingElement>(null)

  // What is open is kept in the address, so that coming back from a stock page shows it again.
  const [params, setParams] = useSearchParams()
  const remember = (ids: string[]) => setParams(ids.length ? { open: ids.join(',') } : {}, { replace: true })

  const load = useCallback((ids: string[]) => {
    const request = ++opening.current
    Promise.all(ids.map(getReport)).then(
      (found) => {
        if (request !== opening.current) return
        setShown(found.filter((r) => !deleted.current.has(r.id)).sort(byAge))
      },
      (err: unknown) => {
        if (request === opening.current) fail(err)
      },
    )
  }, [fail])

  const open = (ids: string[]) => {
    setError(null)
    remember(ids)
    load(ids)
  }

  const [arrivedWith] = useState(() => params.get('open')?.split(',').slice(0, 2) ?? [])
  useEffect(() => {
    if (arrivedWith.length) load(arrivedWith)
  }, [arrivedWith, load])

  // The report appears below the list: take the reader to it.
  useEffect(() => {
    heading.current?.focus()
  }, [shown])

  const remove = (report: SavedSummary) => {
    if (!window.confirm(`Delete the ${title(report)} saved ${saved(report)}?`)) return
    setError(null)
    deleteReport(report.id).then(() => {
      deleted.current.add(report.id)
      setReports((all) => all?.filter((r) => r.id !== report.id) ?? null)
      setShown((all) => all.filter((r) => r.id !== report.id))
      if (shown.some((r) => r.id === report.id)) remember(shown.map((r) => r.id).filter((id) => id !== report.id))
    }, fail)
  }

  const toggle = (id: string) =>
    setChosen((ids) => (ids.includes(id) ? ids.filter((i) => i !== id) : [...ids, id]))

  const [first, second] = shown

  return (
    <section className={embedded ? 'history' : 'page history'}>
      {embedded ? <h2>Saved reports</h2> : <h1>History</h1>}
      {error && <p role="alert">{error}</p>}
      <div className="card history-index">
        {reports === null ? (
          !error && <p className="muted">Loading…</p>
        ) : reports.length === 0 ? (
          <p className="muted empty">Completed reports will appear here.</p>
        ) : (
          <>
            <ul className="history-list">
              {reports.map((r) => (
                <li key={r.id}>
                  <span className="title">
                    {title(r)}
                    <small>Saved {saved(r)}</small>
                  </span>
                  {r.kind === 'weekly' && (
                    <label>
                      <input
                        type="checkbox"
                        aria-label={`Compare ${title(r)} saved ${saved(r)}`}
                        checked={chosen.includes(r.id)}
                        disabled={chosen.length >= 2 && !chosen.includes(r.id)}
                        onChange={() => toggle(r.id)}
                      />
                      Compare
                    </label>
                  )}
                  <button type="button" className="secondary" aria-label={`Open ${title(r)} saved ${saved(r)}`} onClick={() => open([r.id])}>
                    Open
                  </button>
                  {r.deletable && (
                    <button type="button" className="secondary" aria-label={`Delete ${title(r)} saved ${saved(r)}`} onClick={() => remove(r)}>
                      Delete
                    </button>
                  )}
                </li>
              ))}
            </ul>
            <button type="button" disabled={chosen.length !== 2} onClick={() => open(chosen)}>
              Compare two weekly reports
            </button>
          </>
        )}
      </div>
      {first && second ? (
        <>
          <div className="card">
            <h2 ref={heading} tabIndex={-1}>Changes in picks</h2>
            <Changes older={first} newer={second} />
          </div>
          <div className="compare">
            {shown.map((r) => (
              <div className="card" key={r.id}>
                <h2>{title(r)}</h2>
                <Report markdown={r.markdown} name={`weekly-${r.as_of ?? r.id}`} />
              </div>
            ))}
          </div>
        </>
      ) : (
        first && (
          <div className="card">
            <h2 ref={heading} tabIndex={-1}>{title(first)}</h2>
            <Decisions key={first.id} reportId={first.id} />
            <Report key={first.id} markdown={first.markdown} name={`${first.symbol ?? 'weekly'}-${first.as_of ?? first.id}`} />
          </div>
        )
      )}
    </section>
  )
}
