import { startWeeklyReport } from '../api/client'
import Report from '../components/Report'
import { useJob } from '../hooks/useJob'

export default function Weekly({ pollMs }: { pollMs?: number }) {
  const { state, start } = useJob(startWeeklyReport, pollMs)
  const running = state.phase === 'running'

  return (
    <section>
      <h1>Weekly top 10</h1>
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
      {state.phase === 'completed' && <Report markdown={state.markdown} />}
    </section>
  )
}
