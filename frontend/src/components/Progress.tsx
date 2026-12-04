import { useEffect, useState } from 'react'

const elapsed = (since: number) => Math.max(0, Math.floor((Date.now() - since) / 1000))

export default function Progress({ status, since }: { status: 'queued' | 'running'; since: number }) {
  const [seconds, setSeconds] = useState(() => elapsed(since))

  // Read from the clock: browsers slow down timers in hidden tabs.
  useEffect(() => {
    const timer = setInterval(() => setSeconds(elapsed(since)), 1000)
    return () => clearInterval(timer)
  }, [since])

  return (
    <div className="progress">
      <p role="status">{status === 'queued' ? 'Queued…' : 'Researching, this can take a few minutes…'}</p>
      <div className="bar" aria-hidden="true" />
      <small className="muted">
        Elapsed {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}
      </small>
    </div>
  )
}
