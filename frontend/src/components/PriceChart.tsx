import { useEffect, useState } from 'react'
import type { KeyboardEvent, PointerEvent } from 'react'
import { Link } from 'react-router-dom'
import { getStockPrices } from '../api/client'
import type { StockPrices } from '../api/client'
import { useAuth } from '../auth/AuthContext'

type Close = StockPrices['closes'][number]

/** The timelines on offer: how far back each shows, and the years of closes it needs.
 * The shortest count trading sessions, so a weekend or holiday does not empty them. */
const RANGES = [
  { label: '1D', name: '1 day', sessions: 1, years: 1 },
  { label: '5D', name: '5 days', sessions: 5, years: 1 },
  { label: '1M', name: '1 month', days: 31, years: 1 },
  { label: '3M', name: '3 months', days: 92, years: 1 },
  { label: '6M', name: '6 months', days: 183, years: 1 },
  { label: '1Y', name: '1 year', days: 366, years: 1 },
  { label: '2Y', name: '2 years', days: 731, years: 2 },
  { label: '5Y', name: '5 years', days: 1827, years: 5 },
]
const DEFAULT_RANGE = RANGES.find((r) => r.label === '1Y')!

/** The closes of a timeline up to the latest one, starting with the close its change is measured from. */
const within = (closes: Close[], { days, sessions }: { days?: number; sessions?: number }) => {
  if (sessions !== undefined) return closes.slice(-(sessions + 1))
  const latest = closes.at(-1)
  if (!latest) return closes
  const from = new Date(Date.parse(latest.date) - (days ?? 0) * 86_400_000).toISOString().slice(0, 10)
  return closes.filter((c) => c.date >= from)
}

const money = (value: number) => value.toLocaleString('en-US', { style: 'currency', currency: 'USD' })

const change = (from: number, to: number) => {
  const percent = (to / from - 1) * 100
  return `${percent >= 0 ? '+' : ''}${percent.toFixed(1)}%`
}

/** The last close of each month, newest first: the chart's figures in readable form. */
const monthEnds = (closes: Close[]) =>
  closes.filter((c, i) => c.date.slice(0, 7) !== closes[i + 1]?.date.slice(0, 7)).reverse()

function Line({ symbol, closes, asOf }: { symbol: string; closes: Close[]; asOf?: string }) {
  const [at, setAt] = useState<number | null>(null)
  const values = closes.map((c) => c.close)
  const low = Math.min(...values)
  const high = Math.max(...values)
  const last = closes.length - 1
  const x = (i: number) => (i / last) * 100
  const y = (value: number) => (high === low ? 50 : 96 - ((value - low) / (high - low)) * 92)
  const path = closes.map((c, i) => `${i ? 'L' : 'M'}${x(i).toFixed(2)} ${y(c.close).toFixed(2)}`).join(' ')
  const report = asOf && asOf >= closes[0].date && asOf < closes[last].date
    ? closes.reduce((found, c, i) => (c.date <= asOf ? i : found), 0)
    : null

  const point = (e: PointerEvent<HTMLDivElement>) => {
    const box = e.currentTarget.getBoundingClientRect()
    if (box.width > 0) setAt(Math.round(Math.min(1, Math.max(0, (e.clientX - box.left) / box.width)) * last))
  }
  const step = (e: KeyboardEvent) => {
    const move = e.key === 'ArrowLeft' ? -1 : e.key === 'ArrowRight' ? 1 : 0
    if (!move) return
    e.preventDefault()
    setAt((i) => Math.min(last, Math.max(0, (i ?? last) + move)))
  }
  const shown = at === null ? null : closes[at]

  return (
    <>
      <p className="readout" aria-live="polite">
        {shown ? `${shown.date}: ${money(shown.close)}` : `Low ${money(low)}, high ${money(high)}`}
      </p>
      <div
        className="plot"
        role="img"
        aria-label={`${symbol} closing price from ${closes[0].date} to ${closes[last].date}`}
        tabIndex={0}
        onPointerMove={point}
        onPointerDown={point}
        onPointerLeave={() => setAt(null)}
        onKeyDown={step}
        onBlur={() => setAt(null)}
      >
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          <path className="grid" d="M0 4H100M0 50H100M0 96H100" />
          {report !== null && <path className="report-date" d={`M${x(report)} 0V100`} />}
          {at !== null && <path className="cursor" d={`M${x(at)} 0V100`} />}
          <path className="series" d={path} />
        </svg>
        {shown && at !== null && <span className="dot" style={{ left: `${x(at)}%`, top: `${y(shown.close)}%` }} />}
      </div>
      <p className="axis">
        <span>{closes[0].date}</span>
        {report !== null && <span>Dashed: report date</span>}
        <span>{closes[last].date}</span>
      </p>
      <details>
        <summary>Month-end closes</summary>
        <table className="figures">
          <tbody>
            {monthEnds(closes).map((c) => (
              <tr key={c.date}>
                <th scope="row">{c.date}</th>
                <td>{money(c.close)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </>
  )
}

/** One symbol's latest closing price and its closes over a chosen timeline. Give it a `key` of the symbol. */
export function PriceCard({ symbol, asOf }: { symbol: string; asOf?: string }) {
  const { handleApiError } = useAuth()
  const [range, setRange] = useState(DEFAULT_RANGE)
  // The most years asked for so far: a shorter timeline is cut from what is already here.
  const [wanted, setWanted] = useState(1)
  const [loaded, setLoaded] = useState<{ years: number; prices: StockPrices } | null>(null)
  const [failed, setFailed] = useState<number | null>(null) // the years that could not be loaded

  useEffect(() => {
    let current = true
    getStockPrices(symbol, wanted).then(
      (found) => {
        if (!current) return
        // A longer history that cannot be had must not take away the one on screen.
        if (wanted > 1 && found.closes.length === 0) setFailed(wanted)
        else setLoaded({ years: wanted, prices: found })
      },
      (err: unknown) => {
        handleApiError(err)
        if (current) setFailed(wanted)
      },
    )
    return () => {
      current = false
    }
  }, [symbol, wanted, handleApiError])

  const choose = (next: (typeof RANGES)[number]) => {
    setRange(next)
    if (next.years > (loaded?.years ?? 1)) {
      setFailed(null)
      setWanted(next.years)
    }
  }
  const prices = loaded?.prices ?? (failed === null ? null : 'failed')
  const missing = loaded !== null && range.years > loaded.years
  if (prices !== null && prices !== 'failed' && !prices.configured) return null
  const found = prices === null || prices === 'failed' ? null : prices
  const today = found?.latest
  // The latest delayed price is the last point, so that 1D is the latest session's change.
  const all = today ? [...found.closes, { date: today.date, close: today.price }] : (found?.closes ?? [])
  const closes = within(all, range)
  const latest = closes.at(-1)

  return (
    <figure className="price-card" aria-label={`${symbol} price`}>
      <figcaption>
        <Link to={`/stocks/${encodeURIComponent(symbol)}`}>{symbol}</Link>
        {latest && (
          <>
            <strong>{money(latest.close)}</strong>
            <small>
              {today && !today.closed ? 'Delayed price' : 'Last close'} {latest.date}
              {closes.length > 1 && `. ${change(closes[0].close, latest.close)} since ${closes[0].date}`}
              {prices !== null && prices !== 'failed' && prices.stale && '. Could not be updated'}
            </small>
          </>
        )}
      </figcaption>
      {latest && (
        <div className="ranges" role="group" aria-label={`${symbol} chart timeline`}>
          {RANGES.map((r) => (
            <button type="button" key={r.label} aria-label={r.name} aria-pressed={r === range} onClick={() => choose(r)}>
              {r.label}
            </button>
          ))}
        </div>
      )}
      {missing && (
        <p className="muted" role="status">
          {failed === range.years ? 'The longer history is not available just now.' : 'Loading longer history…'}
        </p>
      )}
      {prices === null ? (
        <p className="muted">Loading price…</p>
      ) : !latest ? (
        <p className="muted">
          {prices !== 'failed' && prices.problem === 'rate_limited'
            ? 'The price service is busy. Reload in a minute.'
            : 'Price is not available.'}
        </p>
      ) : (
        closes.length > 1 && <Line key={`${range.label}-${closes.length}`} symbol={symbol} closes={closes} asOf={asOf} />
      )}
    </figure>
  )
}
