import { useCallback, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError, startTickerReport } from '../api/client'
import Progress from '../components/Progress'
import Report from '../components/Report'
import { useAuth } from '../auth/AuthContext'
import { useJob } from '../hooks/useJob'
import { usePreference } from '../preferences'

const INVALID_MESSAGE = 'Enter a valid ticker symbol, e.g. AAPL or BRK.B'
const TOO_MANY_MESSAGE = 'You already have a report running. Please wait for it to finish.'
const TICKER_PATTERN = /^(?=.{1,8}$)[A-Za-z]+(\.[A-Za-z]+)?$/
const MAX_LENGTH = 8
const MAX_RECENT = 6

const isSymbolList = (v: unknown): v is string[] =>
  Array.isArray(v) && v.every((s) => typeof s === 'string' && TICKER_PATTERN.test(s))

function normalise(raw: string): string | null {
  const value = raw.trim()
  if (value.length > MAX_LENGTH || !TICKER_PATTERN.test(value)) return null
  return value.toUpperCase()
}

export default function Ticker({
  pollMs,
  initialSymbol = '',
  searchId = '',
}: {
  pollMs?: number
  initialSymbol?: string
  searchId?: string
}) {
  const [text, setText] = useState(initialSymbol)
  const [seed, setSeed] = useState(searchId)
  const [invalid, setInvalid] = useState(false)
  const ticker = useRef('')
  const [requested, setRequested] = useState('')
  const { state: auth } = useAuth()
  const [recent, setRecent] = usePreference<string[]>(
    `midas.recent.${auth.status === 'signedIn' ? auth.email : ''}`,
    [],
    isSymbolList,
  )

  // A new search refills the box without discarding a report that is still running.
  if (seed !== searchId) {
    setSeed(searchId)
    setText(initialSymbol)
    setInvalid(false)
  }

  const startJob = useCallback(async () => {
    try {
      return await startTickerReport(ticker.current)
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.code === 'VALIDATION_ERROR') setInvalid(true)
        if (err.code === 'TOO_MANY_JOBS') throw new ApiError(err.code, TOO_MANY_MESSAGE, err.status)
      }
      throw err
    }
  }, [])

  const { state, start } = useJob(startJob, pollMs)
  const running = state.phase === 'running'

  const submit = (e?: FormEvent, symbol: string = text) => {
    e?.preventDefault()
    const normalised = normalise(symbol)
    if (normalised === null) {
      setInvalid(true)
      return
    }
    setInvalid(false)
    setText(normalised)
    ticker.current = normalised
    setRequested(normalised)
    setRecent([normalised, ...recent.filter((s) => s !== normalised)].slice(0, MAX_RECENT))
    void start()
  }

  const showAlert = (state.phase === 'failed' && !invalid) || state.phase === 'rejected'

  return (
    <section className="page">
      <h1>Ticker report</h1>
      <div className="columns">
        <div className="card">
          <h2>Analyze a stock</h2>
          <p className="muted">Enter one symbol to get the agent's analysis.</p>
          <form onSubmit={submit} noValidate>
            <label>
              Ticker symbol
              <input
                type="text"
                value={text}
                onChange={(e) => setText(e.target.value)}
                aria-invalid={invalid}
                autoComplete="off"
              />
            </label>
            <button type="submit" disabled={running}>
              Get report
            </button>
          </form>
          {recent.length > 0 && (
            <div className="recent">
              <h3>Recent</h3>
              <div className="chips">
                {recent.map((symbol) => (
                  <button
                    type="button"
                    className="chip"
                    key={symbol}
                    onClick={() => setText(symbol)}
                  >
                    {symbol}
                  </button>
                ))}
                <button type="button" className="link" onClick={() => setRecent([])}>
                  Clear recent
                </button>
              </div>
            </div>
          )}
          {invalid && <p role="alert">{INVALID_MESSAGE}</p>}
          {running && (
            <Progress status={state.status} />
          )}
          {showAlert && (
            <div role="alert">
              <p>{state.phase === 'failed' || state.phase === 'rejected' ? state.message : ''}</p>
              <button type="button" onClick={() => submit()}>
                Try again
              </button>
            </div>
          )}
        </div>
        <div className="card">
          {state.phase === 'completed' ? (
            <Report markdown={state.markdown} name={`${requested}-report`} />
          ) : (
            <p className="muted empty">Your report will appear here.</p>
          )}
        </div>
      </div>
    </section>
  )
}
