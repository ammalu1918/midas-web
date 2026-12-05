import { useEffect, useState } from 'react'
import type { KeyboardEvent, PointerEvent } from 'react'
import { Link } from 'react-router-dom'
import { getStockPrices } from '../api/client'
import type { StockPrices } from '../api/client'
import { useAuth } from '../auth/AuthContext'

type Close = StockPrices['closes'][number]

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

/** One symbol's latest closing price and a year of closes. Give it a `key` of the symbol. */
export function PriceCard({ symbol, asOf }: { symbol: string; asOf?: string }) {
  const { handleApiError } = useAuth()
  const [prices, setPrices] = useState<StockPrices | 'failed' | null>(null)

  useEffect(() => {
    let current = true
    getStockPrices(symbol).then(
      (found) => {
        if (current) setPrices(found)
      },
      (err: unknown) => {
        handleApiError(err)
        if (current) setPrices('failed')
      },
    )
    return () => {
      current = false
    }
  }, [symbol, handleApiError])

  if (prices !== null && prices !== 'failed' && !prices.configured) return null
  const closes = prices === null || prices === 'failed' ? [] : prices.closes
  const latest = closes.at(-1)

  return (
    <figure className="price-card" aria-label={`${symbol} price`}>
      <figcaption>
        <Link to={`/stocks/${encodeURIComponent(symbol)}`}>{symbol}</Link>
        {latest && (
          <>
            <strong>{money(latest.close)}</strong>
            <small>
              Last close {latest.date}
              {closes.length > 1 && `. ${change(closes[0].close, latest.close)} since ${closes[0].date}`}
              {prices !== null && prices !== 'failed' && prices.stale && '. Could not be updated'}
            </small>
          </>
        )}
      </figcaption>
      {prices === null ? (
        <p className="muted">Loading price…</p>
      ) : !latest ? (
        <p className="muted">
          {prices !== 'failed' && prices.problem === 'rate_limited'
            ? 'The price service is busy. Reload in a minute.'
            : 'Price is not available.'}
        </p>
      ) : (
        closes.length > 1 && <Line symbol={symbol} closes={closes} asOf={asOf} />
      )}
    </figure>
  )
}
