import { useCallback, useEffect, useState } from 'react'
import { getTrackRecord } from '../../api/client'
import type { TrackRecord as Data, WeekResult } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'

const percent = (v: number | null) => (v === null ? '–' : `${v > 0 ? '+' : ''}${(v * 100).toFixed(2)}%`)

const STATUS = {
  complete: '',
  incomplete: 'Incomplete: a price or pick detail is missing',
  pending: 'Pending: prices not fetched yet',
  no_picks: 'No buy picks',
}
const PROBLEM = {
  rate_limited: 'Polygon is limiting requests. Refresh in a minute to fill in the rest.',
  unavailable: 'Some prices could not be fetched. Refresh later to try again.',
}

function Week({ week }: { week: WeekResult }) {
  return (
    <tr>
      <td>
        As of {week.as_of}
        {week.start && week.end && (
          <small>
            Closes {week.start} to {week.end}
          </small>
        )}
        {STATUS[week.status] && <small>{STATUS[week.status]}</small>}
        {week.picks.length > 0 && (
          <details>
            <summary>{week.picks.length} picks</summary>
            {week.picks.map((p) => (
              <small key={p.symbol}>
                {p.symbol}: weight {(p.weight * 100).toFixed(1)}%, return {percent(p.return)} from {p.entry_date}
              </small>
            ))}
          </details>
        )}
      </td>
      <td>{percent(week.pick_return)}</td>
      <td>{percent(week.spy_return)}</td>
      <td>{percent(week.difference)}</td>
    </tr>
  )
}

export default function TrackRecord() {
  const { handleApiError } = useAuth()
  const [data, setData] = useState<Data | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const fetchRecord = useCallback(
    () =>
      getTrackRecord().then(
        (next) => {
          setData(next)
          setError(null)
          setLoading(false)
        },
        (err: unknown) => {
          handleApiError(err)
          setError(err instanceof Error && err.message ? err.message : 'Something went wrong. Please try again.')
          setLoading(false)
        },
      ),
    [handleApiError],
  )

  useEffect(() => {
    void fetchRecord()
  }, [fetchRecord])

  const refresh = () => {
    setLoading(true)
    void fetchRecord()
  }

  return (
    <section className="page">
      <h1>Track record</h1>
      <div className="card record">
        <p className="muted">
          Each week's first default report: its buy picks against SPY (an S&amp;P 500 fund) over the same dates.
          Cash earns nothing, and dividends, costs and stop-loss exits are left out, so this is not a trading result.
        </p>
        {error && <p role="alert">{error}</p>}
        {data === null ? (
          loading && <p className="muted">Loading prices…</p>
        ) : !data.configured ? (
          <p className="callout">Track record is not configured. The server needs a Polygon API key.</p>
        ) : (
          <>
            {data.problem && <p role="status">{PROBLEM[data.problem]}</p>}
            {data.weeks.length === 0 ? (
              <p className="muted empty">Saved default weekly reports will appear here.</p>
            ) : (
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      <th>Week</th>
                      <th>Picks</th>
                      <th>SPY</th>
                      <th>Difference</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.weeks.map((w) => (
                      <Week key={w.report_id} week={w} />
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
        <button type="button" className="secondary" onClick={refresh} disabled={loading}>
          Refresh
        </button>
      </div>
    </section>
  )
}
