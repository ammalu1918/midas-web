import { useEffect, useState } from 'react'
import { getMomentumWeek } from '../api/client'
import type { TrackRecord } from '../api/client'

/** From midas docs/validation/momentum.md: average one-week return of the top 10, after costs. */
const BACKTEST = [
  { period: 'Dec 2022 – Jan 2025', top: '+0.42%', benchmark: '+0.18%' },
  { period: 'Jan 2025 – Aug 2026', top: '+1.07%', benchmark: '+0.27%' },
]

const percent = (v: number | null) => (v === null ? '–' : `${v > 0 ? '+' : ''}${(v * 100).toFixed(2)}%`)

export default function MomentumWeek() {
  const [data, setData] = useState<TrackRecord | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    getMomentumWeek().then(setData, () => setFailed(true))
  }, [])

  return (
    <section aria-label="How momentum has done over one week">
      <h3>How this has done over one week</h3>
      <table className="figures" aria-label="Backtest, average week">
        <thead>
          <tr>
            <th scope="col">Backtest, average week</th>
            <th scope="col">Top 10</th>
            <th scope="col">Benchmark</th>
          </tr>
        </thead>
        <tbody>
          {BACKTEST.map((b) => (
            <tr key={b.period}>
              <th scope="row">{b.period}</th>
              <td>{b.top}</td>
              <td>{b.benchmark}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {failed && <p className="muted">Saved results could not be loaded.</p>}
      {data?.configured &&
        (data.weeks.length === 0 ? (
          <p className="muted">No saved momentum top 10 yet.</p>
        ) : (
          <table className="figures" aria-label="Saved reports, one week on">
            <thead>
              <tr>
                <th scope="col">Saved top 10</th>
                <th scope="col">Buys</th>
                <th scope="col">SPY</th>
              </tr>
            </thead>
            <tbody>
              {data.weeks.map((w) => (
                <tr key={w.report_id}>
                  <th scope="row">{w.as_of}</th>
                  {w.status === 'complete' ? (
                    <>
                      <td>{percent(w.pick_return)}</td>
                      <td>{percent(w.spy_return)}</td>
                    </>
                  ) : (
                    <td colSpan={2}>
                      {w.status === 'pending' ? 'Week not over' : w.status === 'no_picks' ? 'No Buys' : 'Incomplete'}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        ))}
      <p className="muted">
        Past results, not a forecast. The backtest was judged on 13 weeks, not one, and its ranking of the names is weak.
        Saved results are before costs.
      </p>
    </section>
  )
}
