import { useEffect, useState } from 'react'

export default function Progress({ status }: { status: 'queued' | 'running' }) {
  const [seconds, setSeconds] = useState(0)

  useEffect(() => {
    const timer = setInterval(() => setSeconds((s) => s + 1), 1000)
    return () => clearInterval(timer)
  }, [])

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
