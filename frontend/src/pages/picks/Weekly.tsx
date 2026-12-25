import { useCallback, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { ApiError, DEFAULT_WEEKLY, MAX_SHORTLIST, startWeeklyReport } from '../../api/client'
import type { Mode, WeeklySettings } from '../../api/client'
import Decisions from '../../components/Decisions'
import MomentumWeek from '../../components/MomentumWeek'
import Progress from '../../components/Progress'
import Report from '../../components/Report'
import History from '../performance/History'
import { rules } from '../../components/results'
import { useAuth } from '../../auth/AuthContext'
import { useJob, useRememberedMeta } from '../../hooks/useJob'

const isSettings = (v: unknown): v is WeeklySettings => {
  const s = v as Partial<WeeklySettings> | null
  const text = (x: unknown) => x === undefined || typeof x === 'string'
  return (
    typeof s?.shortlist === 'number' &&
    typeof s.team === 'boolean' &&
    [undefined, 'balanced', 'momentum'].includes(s.mode) &&
    text(s.model) &&
    text(s.analyst_model)
  )
}

// The earnings-yield screen is no longer offered; its saved reports can still be read.
const ABOUT: Record<Exclude<Mode, 'long_term_value'>, string> = {
  balanced: "Value, quality, momentum and low volatility pick the names; the agent's research decides each call.",
  momentum:
    'Only stocks that pass every Buy test, strongest recent performers first. Fixed rules from prices, no model. Its backtest passed, but the evidence is modest.',
}

type Offered = Exclude<Mode, 'long_term_value'>

// Balanced is sent without a mode, as before there were any. There is no team and the agent's own model is used.
const settingsFor = (shortlist: number, mode: Mode): WeeklySettings =>
  mode === 'balanced' ? { shortlist, team: false } : { shortlist, team: false, mode }

export default function Weekly({ pollMs, embedded = false }: { pollMs?: number; embedded?: boolean }) {
  const { state: auth } = useAuth()
  const jobKey = auth.status === 'signedIn' ? `midas.job.weekly.${auth.email}` : ''
  // The settings of the report this page was last showing or running.
  const remembered = useRememberedMeta(jobKey)
  const [initial] = useState(() => {
    const meta = remembered()
    return isSettings(meta) ? meta : DEFAULT_WEEKLY
  })
  const [shortlist, setShortlist] = useState(initial.shortlist)
  const [mode, setMode] = useState<Offered>((initial.mode as Offered | undefined) ?? 'balanced')
  // The settings of the report being run or shown, which the controls may since have left.
  const [requested, setRequested] = useState(initial)
  const latest = useRef(initial)
  const startJob = useCallback(async () => {
    const settings = settingsFor(shortlist, mode)
    setRequested(settings)
    try {
      return await startWeeklyReport(settings)
    } catch (err) {
      if (err instanceof ApiError && err.code === 'TOO_MANY_JOBS') {
        throw new ApiError(err.code, 'You already have a weekly report running. Please wait for it to finish.', err.status)
      }
      throw err
    }
  }, [shortlist, mode])
  const resume = useMemo(() => (jobKey ? { key: jobKey, meta: () => latest.current } : undefined), [jobKey])
  const { state, start: startRun } = useJob(startJob, pollMs, resume)
  const start = () => {
    latest.current = settingsFor(shortlist, mode)
    void startRun()
  }
  const [params] = useSearchParams()
  // A link to a saved report (?open=) opens the list.
  const [past, setPast] = useState(() => params.has('open') || params.has('past'))
  const running = state.phase === 'running'
  const strategy = rules(mode)
  const asked = rules(requested.mode)
  const isDefault = mode === 'balanced' && shortlist === DEFAULT_WEEKLY.shortlist

  return (
    <section className={embedded ? 'weekly-run' : 'page'}>
      {!embedded && <h1>Weekly top 10</h1>}
      <div className="columns">
        <div className="card">
          <h2>Last completed week</h2>
          <p className="muted">The top names, grouped by the call made on them. A report is dated the last completed Friday, shared, and reused until the next one.</p>
          <fieldset className="settings" disabled={running}>
            <legend>Settings</legend>
            <label>
              Strategy
              <select value={mode} onChange={(e) => setMode(e.target.value as Offered)}>
                <option value="balanced">Balanced</option>
                <option value="momentum">Momentum</option>
                <option value="short_term_value" disabled>
                  Short-term value (not available yet)
                </option>
              </select>
            </label>
            <p className="muted">{ABOUT[mode]}</p>
            {mode === 'momentum' && <MomentumWeek />}
            <label>
              Shortlist size
              <select value={shortlist} onChange={(e) => setShortlist(Number(e.target.value))}>
                {Array.from({ length: MAX_SHORTLIST }, (_, i) => i + 1).map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
            </label>
            {!isDefault && (
              <p className="muted">With these settings the week's paper orders are left unchanged.</p>
            )}
          </fieldset>
          {state.phase !== 'completed' && <p className="callout">A new report can take a few minutes.</p>}
          {state.phase !== 'failed' && state.phase !== 'rejected' && (
            <button type="button" onClick={start} disabled={running}>
              Get the weekly {strategy ? `${strategy.name} ` : ''}top {shortlist}
            </button>
          )}
          {running && (
            <Progress status={state.status} since={state.since} />
          )}
          {(state.phase === 'failed' || state.phase === 'rejected') && (
            <div role="alert">
              <p>{state.message}</p>
              <button type="button" onClick={start}>
                Try again
              </button>
            </div>
          )}
        </div>
        <div className="card">
          {state.phase === 'completed' ? (
            <>
              <Decisions key={state.id} reportId={state.id} />
              <Report
                markdown={state.markdown}
                name={`weekly-${asked ? `${asked.name.replaceAll(' ', '-')}-` : ''}top-${requested.shortlist}${requested.team ? '-team' : ''}`}
              />
            </>
          ) : (
            <p className="muted empty">Your report will appear here.</p>
          )}
        </div>
      </div>
      <details className="past-reports" open={past} onToggle={(e) => setPast((e.target as HTMLDetailsElement).open)}>
        <summary>Past reports</summary>
        {past && <History embedded />}
      </details>
    </section>
  )
}
