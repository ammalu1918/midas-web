import { useCallback, useState } from 'react'
import { ApiError, DEFAULT_WEEKLY, MAX_SHORTLIST, startWeeklyReport } from '../api/client'
import Progress from '../components/Progress'
import Report from '../components/Report'
import { useJob } from '../hooks/useJob'

export default function Weekly({ pollMs }: { pollMs?: number }) {
  const [shortlist, setShortlist] = useState(DEFAULT_WEEKLY.shortlist)
  const [team, setTeam] = useState(DEFAULT_WEEKLY.team)
  // The settings of the report being run or shown, which the controls may since have left.
  const [requested, setRequested] = useState(DEFAULT_WEEKLY)
  const startJob = useCallback(async () => {
    setRequested({ shortlist, team })
    try {
      return await startWeeklyReport({ shortlist, team })
    } catch (err) {
      if (err instanceof ApiError && err.code === 'TOO_MANY_JOBS') {
        throw new ApiError(err.code, 'You already have a weekly report running. Please wait for it to finish.', err.status)
      }
      throw err
    }
  }, [shortlist, team])
  const { state, start } = useJob(startJob, pollMs)
  const running = state.phase === 'running'
  const isDefault = shortlist === DEFAULT_WEEKLY.shortlist && team === DEFAULT_WEEKLY.team

  return (
    <section className="page">
      <h1>Weekly top 10</h1>
      <div className="columns">
        <div className="card">
          <h2>This week</h2>
          <p className="muted">The agent's top picks. Reports are shared and reused for the week.</p>
          <fieldset className="settings" disabled={running}>
            <legend>Settings</legend>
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
            <label className="check">
              <input type="checkbox" checked={team} onChange={(e) => setTeam(e.target.checked)} />
              Agent team
            </label>
            <p className="muted">A team run takes longer and costs more model tokens.</p>
            {!isDefault && (
              <p className="muted">With these settings the week's paper orders are left unchanged.</p>
            )}
          </fieldset>
          {state.phase !== 'completed' && <p className="callout">A new report can take a few minutes.</p>}
          {state.phase !== 'failed' && state.phase !== 'rejected' && (
            <button type="button" onClick={start} disabled={running}>
              Get this week's top {shortlist}
            </button>
          )}
          {running && (
            <Progress status={state.status} />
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
            <Report
              markdown={state.markdown}
              name={`weekly-top-${requested.shortlist}${requested.team ? '-team' : ''}`}
            />
          ) : (
            <p className="muted empty">Your report will appear here.</p>
          )}
        </div>
      </div>
    </section>
  )
}
