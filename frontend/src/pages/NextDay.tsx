import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, getNextDay, updateNextDay } from '../api/client'
import type { NextDay as Data } from '../api/client'
import { useAuth } from '../auth/AuthContext'

const money = (v: number) => v.toLocaleString('en-US', { style: 'currency', currency: 'USD' })
const percent = (v: number) => `${v > 0 ? '+' : ''}${(v * 100).toFixed(2)}%`
const tone = (v: number) => (v > 0 ? 'up' : v < 0 ? 'down' : undefined)
const stock = (symbol: string) => <Link to={`/stocks/${encodeURIComponent(symbol)}`}>{symbol}</Link>

function Table({ label, head, rows }: { label: string; head: string[]; rows: React.ReactNode }) {
  return (
    <section className="card">
      <h2>{label}</h2>
      <div className="table-scroll" role="group" aria-label={`${label} table`} tabIndex={0}>
        <table className="ranked" aria-label={label}>
          <thead>
            <tr>
              {head.map((h) => (
                <th scope="col" key={h}>
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>{rows}</tbody>
        </table>
      </div>
    </section>
  )
}

function Result({ data }: { data: Data }) {
  const { record } = data
  return (
    <>
      {data.problems.length > 0 && (
        <p role="note">Could not fetch {data.problems.join(', ')}. The figures below may be off.</p>
      )}
      <p className="muted">
        {data.as_of ? `Matched at the close on ${data.as_of}.` : 'No day has been measured yet.'} The test bought at the
        next session’s open and sold at that close.
      </p>
      {data.picks.length ? (
        <Table
          label="Matches"
          head={['Ticker', 'Close', 'Volume against its average']}
          rows={data.picks.map((p) => (
            <tr key={p.ticker}>
              <th scope="row">{stock(p.ticker)}</th>
              <td>{money(p.close)}</td>
              <td>{p.volume_multiple.toFixed(1)}×</td>
            </tr>
          ))}
        />
      ) : (
        <p role="status">No stock matched that day.</p>
      )}
      {record.days ? (
        <>
          <Table
            label="What past lists did next day"
            head={['Matched', 'Tickers', 'After costs', 'Average S&P 500 stock']}
            rows={record.rows.map((r) => (
              <tr key={r.day}>
                <th scope="row">{r.day}</th>
                <td>{r.tickers.join(', ')}</td>
                <td className={tone(r.return)}>{percent(r.return)}</td>
                <td className={tone(r.market)}>{percent(r.market)}</td>
              </tr>
            ))}
          />
          <p className="muted">
            Since {record.from}: {record.days} {record.days === 1 ? 'day' : 'days'}, {record.trades}{' '}
            {record.trades === 1 ? 'trade' : 'trades'}. Average day {percent(record.mean)} against{' '}
            {percent(record.market)}; {Math.round(record.hit * 100)}% of trades made money. Months of days are needed
            before this says anything.
          </p>
        </>
      ) : (
        <p className="muted">No list since {record.from} has had its next day yet.</p>
      )}
    </>
  )
}

export default function NextDay() {
  const { handleApiError } = useAuth()
  const [data, setData] = useState<Data | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(true)

  const failed = (err: unknown) => {
    handleApiError(err)
    setError(err instanceof ApiError ? err.message : 'The list could not be loaded.')
  }

  useEffect(() => {
    getNextDay()
      .then(setData, failed)
      .finally(() => setBusy(false))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const update = () => {
    setBusy(true)
    setError('')
    updateNextDay()
      .then(setData, failed)
      .finally(() => setBusy(false))
  }

  return (
    <div className="page">
      <h1>Next day</h1>
      <p role="note" className="card">
        <strong>This rule failed its test. These are not recommendations.</strong> From 2022 to 2026, buying S&P 500
        stocks that closed near their high on heavy volume, and selling the next day, lost 0.11% a day after costs. Only
        48% of trades made money. To try it, use pretend money in <Link to="/portfolio">Paper portfolio</Link>.
      </p>
      <p>
        <button type="button" onClick={update} disabled={busy}>
          Update prices
        </button>{' '}
        <span className="muted">A day’s prices are complete after 8:15 PM Eastern.</span>
      </p>
      {busy && <p role="status">Working. This takes up to a minute.</p>}
      {error && <p role="alert">{error}</p>}
      {data && <Result data={data} />}
    </div>
  )
}
