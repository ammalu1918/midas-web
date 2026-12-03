import { useCallback, useEffect, useRef, useState } from 'react'
import { getJob } from '../api/client'
import type { Job } from '../api/client'
import { useAuth } from '../auth/AuthContext'

export type JobState =
  | { phase: 'idle' }
  | { phase: 'running'; status: 'queued' | 'running' }
  | { phase: 'completed'; markdown: string }
  | { phase: 'rejected'; message: string }
  | { phase: 'failed'; message: string }

export const DEFAULT_POLL_MS = 3000
const GENERIC_FAILURE = 'Something went wrong. Please try again.'

function toState(job: Job): JobState {
  switch (job.status) {
    case 'queued':
      return { phase: 'running', status: 'queued' }
    case 'running':
      return { phase: 'running', status: 'running' }
    case 'completed':
      return { phase: 'completed', markdown: job.report?.markdown ?? '' }
    case 'rejected':
      return { phase: 'rejected', message: job.message ?? GENERIC_FAILURE }
    default:
      return { phase: 'failed', message: job.message ?? GENERIC_FAILURE }
  }
}

/** Starts a job via `startJob`, then polls getJob until it reaches a final state. */
export function useJob(startJob: () => Promise<Job>, pollMs: number = DEFAULT_POLL_MS) {
  const { handleApiError } = useAuth()
  const [state, setState] = useState<JobState>({ phase: 'idle' })
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const run = useRef(0) // incremented to invalidate in-flight work

  const cancel = useCallback(() => {
    run.current++
    if (timer.current) clearTimeout(timer.current)
    timer.current = null
  }, [])

  useEffect(() => cancel, [cancel])

  const start = useCallback(async () => {
    cancel()
    const id = run.current
    const alive = () => run.current === id
    const fail = (err: unknown) => {
      if (!alive()) return
      handleApiError(err)
      setState({
        phase: 'failed',
        message: err instanceof Error && err.message ? err.message : GENERIC_FAILURE,
      })
    }
    const apply = (job: Job) => {
      if (!alive()) return
      if (job.status === 'completed' && !job.report) {
        // the start response may omit the report: fetch the full job
        poll(job.id)
        return
      }
      const next = toState(job)
      setState(next)
      if (next.phase === 'running') timer.current = setTimeout(() => poll(job.id), pollMs)
    }
    const poll = (jobId: string) => {
      getJob(jobId).then(apply, fail)
    }
    setState({ phase: 'running', status: 'queued' })
    try {
      apply(await startJob())
    } catch (err) {
      fail(err)
    }
  }, [cancel, handleApiError, pollMs, startJob])

  return { state, start }
}
