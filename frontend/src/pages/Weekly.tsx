import { useCallback, useMemo, useRef, useState } from 'react'
import { ApiError, DEFAULT_WEEKLY, MAX_SHORTLIST, startWeeklyReport } from '../api/client'
import type { Mode, WeeklySettings } from '../api/client'
import Decisions from '../components/Decisions'
import Progress from '../components/Progress'
import Report from '../components/Report'
import { rules } from '../components/results'
import { useAuth } from '../auth/AuthContext'
import { useJob, useRememberedMeta } from '../hooks/useJob'

const isSettings = (v: unknown): v is WeeklySettings => {
  const s = v as Partial<WeeklySettings> | null
  return typeof s?.shortlist === 'number' && typeof s.team === 'boolean' && [undefined, 'balanced', 'momentum', 'long_term_value'].includes(s.mode)
}

const ABOUT: Record<Mode, string> = {
  balanced: "Value, quality, momentum and low volatility pick the names; the agent's research decides each call.",
  momentum:
    'Only stocks that pass every Buy test, strongest recent performers first. Fixed rules from prices, no model, and not validated by a backtest.',
  long_term_value:
    'Earnings yield and return on assets, using average years for cyclical companies. Fixed rules, no model, REITs left out, and not validated by a backtest.',
}

// Balanced is sent without a mode, as before there were any.
const settingsFor = (shortlist: number, team: boolean, mode: Mode): WeeklySettings =>
  mode === 'balanced' ? { shortlist, team } : { shortlist, team: false, mode }

export default function Weekly({ pollMs }: { pollMs?: number }) {
  const { state: auth } = useAuth()
  const jobKey = auth.status === 'signedIn' ? `midas.job.weekly.${auth.email}` : ''
  // The settings of the report this page was last showing or running.
  const remembered = useRememberedMeta(jobKey)
  const [initial] = useState(() => {
    const meta = remembered()
    return isSettings(meta) ? meta : DEFAULT_WEEKLY
  })
  const [shortlist, setShortlist] = useState(initial.shortlist)
  const [team, setTeam] = useState(initial.team)
  const [mode, setMode] = useState<Mode>(initial.mode ?? 'balanced')
  // The settings of the report being run or shown, which the controls may since have left.
  const [requested, setRequested] = useState(initial)
  const latest = useRef(initial)
  const startJob = useCallback(async () => {
    const settings = settingsFor(shortlist, team, mode)
    setRequested(settings)
    try {
      return await startWeeklyReport(settings)
    } catch (err) {
      if (err instanceof ApiError && err.code === 'TOO_MANY_JOBS') {
        throw new ApiError(err.code, 'You already have a weekly report running. Please wait for it to finish.', err.status)
      }
      throw err
    }
  }, [shortlist, team, mode])
  const resume = useMemo(() => (jobKey ? { key: jobKey, meta: () => latest.current } : undefined), [jobKey])
  const { state, start: startRun } = useJob(startJob, pollMs, resume)
  const start = () => {
    latest.current = settingsFor(shortlist, team, mode)
    void startRun()
  }
  const running = state.phase === 'running'
  const strategy = rules(mode)
  const asked = rules(requested.mode)
  const isDefault = mode === 'balanced' && shortlist === DEFAULT_WEEKLY.shortlist && team === DEFAULT_WEEKLY.team

  return (
    <section className="page">
      <h1>Weekly top 10</h1>
      <div className="columns">
        <div className="card">
          <h2>Last completed week</h2>
          <p className="muted">The top names, grouped by the call made on them. A report is dated the last completed Friday, shared, and reused until the next one.</p>
          <fieldset className="settings" disabled={running}>
            <legend>Settings</legend>
            <label>
              Strategy
              <select value={mode} onChange={(e) => setMode(e.target.value as Mode)}>
                <option value="balanced">Balanced</option>
                <option value="momentum">Momentum</option>
                <option value="long_term_value">Long-term value</option>
                <option value="short_term_value" disabled>
                  Short-term value (not available yet)
                </option>
              </select>
            </label>
            <p className="muted">{ABOUT[mode]}</p>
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
            {mode === 'balanced' && (
              <>
                <label className="check">
                  <input type="checkbox" checked={team} onChange={(e) => setTeam(e.target.checked)} />
                  Agent team
                </label>
                <p className="muted">A team run takes longer and costs more model tokens.</p>
              </>
            )}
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
    </section>
  )
}
