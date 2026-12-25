import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, applyCorePlan, getCorePlan } from '../../api/client'
import type { CorePlan } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'
import { usePreference } from '../../preferences'

const money = (v: number) => v.toLocaleString('en-US', { style: 'currency', currency: 'USD' })
const SHARES = [0, 10, 20, 30, 40, 50]
const isShare = (v: unknown): v is number => SHARES.includes(v as number)
const PART = { core: 'Index core', momentum: 'Momentum', 'off the list': 'Not on the list' }

export default function MyPlan() {
  const { handleApiError } = useAuth()
  const [active, setActive] = usePreference('midas.plan.active', 20, isShare)
  const [data, setData] = useState<CorePlan | null>(null)
  const [error, setError] = useState('')
  const [done, setDone] = useState('')
  const [busy, setBusy] = useState(false)

  const fail = useCallback(
    (err: unknown) => {
      handleApiError(err)
      setError(err instanceof ApiError ? err.message : 'The plan could not be loaded.')
    },
    [handleApiError],
  )
  const load = useCallback(() => getCorePlan(active).then((found) => { setData(found); setError('') }, fail), [active, fail])
  useEffect(() => {
    void load()
  }, [load])

  const due = data?.rows.filter((r) => r.action) ?? []
  const record = async () => {
    if (!window.confirm(`Record ${due.length} pretend trades in your paper portfolio?`)) return
    setBusy(true)
    setDone('')
    try {
      await applyCorePlan(active)
      setDone('Recorded.')
      await load()
    } catch (err) {
      fail(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="page">
      <h1>My plan</h1>
      <p className="muted">
        Most of your paper money in an S&P 500 index fund (SPY), and a smaller part you can afford to see lag it, in the
        stocks the momentum rules call a Buy. A stock that drops below its trend leaves the list, and its money waits in
        cash. Pretend trades only.
      </p>
      <label>
        Momentum part{' '}
        <select value={active} onChange={(e) => { setDone(''); setData(null); setActive(Number(e.target.value)) }}>
          {SHARES.map((share) => (
            <option key={share} value={share}>
              {share}% (index {100 - share}%)
            </option>
          ))}
        </select>
      </label>
      {error && <p role="alert">{error}</p>}
      {!data ? (
        !error && <p role="status">Loading…</p>
      ) : data.as_of === null ? (
        <p role="status">
          There is no momentum report yet. Run one on <Link to="/review?run=1">This week</Link> with the Momentum strategy.
        </p>
      ) : (
        <>
          <p className="muted">
            Following the momentum report of {data.as_of}. Total {money(data.total ?? 0)}.
          </p>
          {data.stale && (
            <p role="alert">
              That report is old. Run a new one on <Link to="/review?run=1">This week</Link> before trading.
            </p>
          )}
          <section className="card">
            <div className="table-scroll" role="group" aria-label="Plan table" tabIndex={0}>
              <table className="ranked" aria-label="Plan">
                <thead>
                  <tr>
                    {['Ticker', 'Part', 'Price', 'Now', 'Target', 'Trade'].map((h) => (
                      <th scope="col" key={h}>
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.rows.map((r) => (
                    <tr key={r.symbol}>
                      <th scope="row">
                        <Link to={`/stocks/${encodeURIComponent(r.symbol)}`}>{r.symbol}</Link>
                      </th>
                      <td>{PART[r.part]}</td>
                      <td>{money(r.price)}</td>
                      <td>{money(r.value)}</td>
                      <td>{money(r.target)}</td>
                      <td>{r.action ? `${r.action === 'buy' ? 'Buy' : 'Sell'} ${r.quantity}` : '–'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          {data.left_alone.length > 0 && <p className="muted">Left to auto trade: {data.left_alone.join(', ')}.</p>}
          {due.length === 0 ? (
            <p role="status">Nothing to trade.</p>
          ) : (
            <button type="button" onClick={() => void record()} disabled={busy || data.stale}>
              Record these pretend trades
            </button>
          )}
          {done && <p role="status">{done}</p>}
        </>
      )}
      <p className="muted">
        Look once a month. Momentum passed its backtest by a small margin and can lag the index for long stretches or fall
        sharply; this mix has not been tested as a whole. <Link to="/portfolio">Paper portfolio</Link> compares the result
        with the same money in SPY.
      </p>
    </div>
  )
}
