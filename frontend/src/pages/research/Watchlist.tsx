import { useCallback, useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { addToWatchlist, getReport, getWatchlist, getWatchlistQuotes, removeFromWatchlist } from '../../api/client'
import type { SavedReport, Watchlist as List } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'
import { AnalysisResult, useAnalysis } from '../../components/Analysis'
import { PriceCard } from '../../components/PriceChart'
import Report from '../../components/Report'
import { INVALID_TICKER_MESSAGE, normaliseTicker } from '../../tickers'

const money = (v: number) => v.toLocaleString('en-US', { style: 'currency', currency: 'USD' })
const change = (pct: number) => `${pct > 0 ? '+' : ''}${pct.toFixed(2)}%`

/** Reading and editing the list never starts a report: only "Analyze" does. */
export default function Watchlist() {
  const { handleApiError } = useAuth()
  const [list, setList] = useState<List | null>(null)
  const [text, setText] = useState('')
  const [shown, setShown] = useState<SavedReport | null>(null)
  const [quotes, setQuotes] = useState<Awaited<ReturnType<typeof getWatchlistQuotes>>['quotes']>({})
  const analysis = useAnalysis()
  const [error, setError] = useState<string | null>(null)
  // One change at a time, so an older answer cannot undo a newer one.
  const [busy, setBusy] = useState(false)
  const opening = useRef({ request: 0, symbol: '' })
  const heading = useRef<HTMLHeadingElement>(null)

  useEffect(() => {
    heading.current?.focus()
  }, [shown])

  const fail = useCallback(
    (err: unknown) => {
      handleApiError(err)
      setError(err instanceof Error && err.message ? err.message : 'Something went wrong. Please try again.')
    },
    [handleApiError],
  )

  const finished = analysis.state.phase === 'completed'
  useEffect(() => {
    // Again once an analysis finishes, to offer the new report.
    getWatchlist().then(setList, fail)
  }, [fail, finished])

  const symbols = list?.symbols.map((s) => s.symbol).join() ?? ''
  useEffect(() => {
    if (!symbols) return
    // Now and each minute. A missed refresh leaves the prices as they were.
    const load = () => void getWatchlistQuotes().then((found) => setQuotes(found.quotes), handleApiError)
    load()
    const timer = window.setInterval(load, 60_000)
    return () => window.clearInterval(timer)
  }, [symbols, handleApiError])

  const analyze = (symbol: string) => {
    opening.current.request++
    setShown(null)
    analysis.run(symbol)
  }

  const add = (e: FormEvent) => {
    e.preventDefault()
    const symbol = normaliseTicker(text)
    if (symbol === null) {
      setError(INVALID_TICKER_MESSAGE)
      return
    }
    setError(null)
    setBusy(true)
    addToWatchlist(symbol)
      .then((next) => {
        setList(next)
        // Keep anything typed while the request was out.
        setText((t) => (normaliseTicker(t) === symbol ? '' : t))
      }, fail)
      .finally(() => setBusy(false))
  }

  const remove = (symbol: string) => {
    setError(null)
    setBusy(true)
    removeFromWatchlist(symbol)
      .then(() => {
        if (opening.current.symbol === symbol) opening.current.request++
        setList((l) => l && { ...l, symbols: l.symbols.filter((s) => s.symbol !== symbol) })
        setShown((r) => (r?.symbol === symbol ? null : r))
      }, fail)
      .finally(() => setBusy(false))
  }

  const open = (symbol: string, id: string) => {
    const request = opening.current.request + 1
    opening.current = { request, symbol }
    setError(null)
    getReport(id).then(
      (report) => {
        if (request === opening.current.request) setShown(report)
      },
      (err: unknown) => {
        if (request === opening.current.request) fail(err)
      },
    )
  }

  return (
    <section className="page history">
      <h1>Watchlist</h1>
      {error && <p role="alert">{error}</p>}
      <div className="card history-index">
        <form className="add-symbol" onSubmit={add} noValidate>
          <label>
            Add a symbol
            <input type="text" value={text} onChange={(e) => setText(e.target.value)} autoComplete="off" />
          </label>
          <button type="submit" disabled={busy || list === null}>
            Add
          </button>
        </form>
        {list === null ? (
          !error && <p className="muted">Loading…</p>
        ) : list.symbols.length === 0 ? (
          <p className="muted empty">Symbols you add will appear here.</p>
        ) : (
          <>
            <ul className="history-list">
              {list.symbols.map(({ symbol, latest }) => (
                <li key={symbol}>
                  <span className="title">
                    <Link to={`/stocks/${encodeURIComponent(symbol)}`}>{symbol}</Link>
                    {quotes[symbol] ? (
                      <span className="quote">
                        {' '}
                        {money(quotes[symbol].price)}{' '}
                        <span className={quotes[symbol].change_pct > 0 ? 'up' : quotes[symbol].change_pct < 0 ? 'down' : undefined}>
                          {change(quotes[symbol].change_pct)}
                        </span>
                      </span>
                    ) : (
                      <span className="quote muted"> –</span>
                    )}
                    <small>
                      {latest ? `Latest report ${new Date(latest.completed_at).toLocaleString()}` : 'No report yet'}
                    </small>
                  </span>
                  {latest && (
                    <button type="button" className="secondary" aria-label={`Open ${symbol} report`} onClick={() => open(symbol, latest.id)}>
                      Open
                    </button>
                  )}
                  <button type="button" aria-label={`Analyze ${symbol}`} disabled={analysis.running} onClick={() => analyze(symbol)}>
                    Analyze
                  </button>
                  <button type="button" className="secondary" aria-label={`Remove ${symbol}`} disabled={busy} onClick={() => remove(symbol)}>
                    Remove
                  </button>
                </li>
              ))}
            </ul>
            <p className="muted">
              {list.symbols.length} of {list.limit} symbols. Prices are about 15 minutes late; the change is on the day.
            </p>
          </>
        )}
      </div>
      <AnalysisResult analysis={analysis} />
      {shown && (
        <div className="card">
          <h2 ref={heading} tabIndex={-1}>{shown.symbol} analysis</h2>
          {shown.symbol && <PriceCard key={`price-${shown.symbol}`} symbol={shown.symbol} />}
          <Report key={shown.id} markdown={shown.markdown} name={`${shown.symbol}-report`} />
        </div>
      )}
    </section>
  )
}
