import { useCallback, useMemo, useRef, useState } from 'react'
import { ApiError, startTickerReport } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { useJob, useRememberedMeta } from '../hooks/useJob'
import Decisions from './Decisions'
import Progress from './Progress'
import Report from './Report'

const TOO_MANY_MESSAGE = 'You already have a report running. Please wait for it to finish.'

/**
 * The agent's analysis of one symbol, started where it is asked for. A person has one at a time,
 * so every page that offers it sees the same one.
 */
export function useAnalysis(pollMs?: number) {
  const { state: auth } = useAuth()
  const email = auth.status === 'signedIn' ? auth.email : ''
  const jobKey = email ? `midas.job.ticker.${email}` : ''
  const remembered = useRememberedMeta(jobKey)
  const [left] = useState(() => {
    const meta = remembered()
    return typeof meta === 'string' ? meta : ''
  })
  const ticker = useRef(left)
  const [symbol, setSymbol] = useState(left)

  const startJob = useCallback(async () => {
    try {
      return await startTickerReport(ticker.current)
    } catch (err) {
      if (err instanceof ApiError && err.code === 'TOO_MANY_JOBS') throw new ApiError(err.code, TOO_MANY_MESSAGE, err.status)
      throw err
    }
  }, [])

  const resume = useMemo(() => (jobKey ? { key: jobKey, meta: () => ticker.current } : undefined), [jobKey])
  const { state, start } = useJob(startJob, pollMs, resume)

  const run = (wanted: string) => {
    ticker.current = wanted
    setSymbol(wanted)
    void start()
  }

  return { symbol, state, running: state.phase === 'running', run }
}

/** The analysis as it stands: nothing, progress, why it failed, or the report. */
export function AnalysisResult({ analysis }: { analysis: ReturnType<typeof useAnalysis> }) {
  const { symbol, state, run } = analysis
  if (state.phase === 'idle') return null
  return (
    <div className="card">
      <h2>{symbol} analysis</h2>
      {state.phase === 'running' && <Progress status={state.status} since={state.since} />}
      {(state.phase === 'failed' || state.phase === 'rejected') && (
        <div role="alert">
          <p>{state.message}</p>
          <button type="button" onClick={() => run(symbol)}>
            Try again
          </button>
        </div>
      )}
      {state.phase === 'completed' && (
        <>
          <Decisions key={state.id} reportId={state.id} />
          <Report markdown={state.markdown} name={`${symbol}-report`} />
        </>
      )}
    </div>
  )
}
