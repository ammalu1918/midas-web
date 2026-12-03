import { startWeeklyReport } from '../api/client'
import Report from '../components/Report'
import { useJob } from '../hooks/useJob'

export default function Weekly({ pollMs }: { pollMs?: number }) {
  const { state, start } = useJob(startWeeklyReport, pollMs)
  const running = state.phase === 'running'

  return (
    <section className="page">
      <h1>Weekly top 10</h1>
      <div className="columns">
        <div className="card">
          <h2>This week</h2>
          <p className="muted">The agent's top picks. The report is shared and reused for the week.</p>
          <p className="callout">A new report can take a few minutes.</p>
          {(state.phase === 'idle' || running) && (
            <button type="button" onClick={start} disabled={running}>
              Get this week's top 10
            </button>
          )}
          {running && (
            <p role="status">
              {state.status === 'queued' ? 'Queued…' : 'Researching, this can take a few minutes…'}
            </p>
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
            <Report markdown={state.markdown} />
          ) : (
            <p className="muted empty">Your report will appear here.</p>
          )}
        </div>
      </div>
    </section>
  )
}
