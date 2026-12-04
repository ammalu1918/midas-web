import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, getJob } from '../api/client'
import type { Job } from '../api/client'
import { useAuth } from '../auth/AuthContext'

export type JobState =
  | { phase: 'idle' }
  | { phase: 'running'; status: 'queued' | 'running'; since: number }
  | { phase: 'completed'; id: string; markdown: string }
  | { phase: 'rejected'; message: string }
  | { phase: 'failed'; message: string }

export const DEFAULT_POLL_MS = 3000
const GENERIC_FAILURE = 'Something went wrong. Please try again.'

/** A job still running, remembered so that leaving its page does not lose it. */
export interface Pending {
  id: string
  since: number
  meta: unknown
}

export function readPending(key: string): Pending | null {
  try {
    const value = JSON.parse(window.sessionStorage.getItem(key) ?? 'null') as Partial<Pending> | null
    return value && typeof value.id === 'string' && typeof value.since === 'number' ? (value as Pending) : null
  } catch {
    return null
  }
}

function writePending(key: string, pending: Pending | null) {
  try {
    if (pending) window.sessionStorage.setItem(key, JSON.stringify(pending))
    else window.sessionStorage.removeItem(key)
  } catch {
    // storage unavailable: the job is simply not remembered
  }
}

function toState(job: Job, since: number): JobState {
  switch (job.status) {
    case 'queued':
      return { phase: 'running', status: 'queued', since }
    case 'running':
      return { phase: 'running', status: 'running', since }
    case 'completed':
      return { phase: 'completed', id: job.id, markdown: job.report?.markdown ?? '' }
    case 'rejected':
      return { phase: 'rejected', message: job.message ?? GENERIC_FAILURE }
    default:
      return { phase: 'failed', message: job.message ?? GENERIC_FAILURE }
  }
}

export interface Resume {
  /** Where the running job is remembered; per user and kind. */
  key: string
  /** What the page needs back to describe the job, read when it is started. */
  meta: () => unknown
}

/** Starts a job via `startJob`, then polls getJob until it reaches a final state. */
export function useJob(startJob: () => Promise<Job>, pollMs: number = DEFAULT_POLL_MS, resume?: Resume) {
  const { handleApiError } = useAuth()
  const key = resume?.key
  const [state, setState] = useState<JobState>(() => {
    const pending = key ? readPending(key) : null
    return pending ? { phase: 'running', status: 'running', since: pending.since } : { phase: 'idle' }
  })
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const run = useRef(0) // incremented to invalidate in-flight work

  const cancel = useCallback(() => {
    run.current++
    if (timer.current) clearTimeout(timer.current)
    timer.current = null
  }, [])

  const fail = useCallback(
    (err: unknown) => {
      handleApiError(err)
      // The server no longer knows the job: there is nothing to come back to.
      if (key && err instanceof ApiError && err.status === 404) writePending(key, null)
      setState({
        phase: 'failed',
        message: err instanceof Error && err.message ? err.message : GENERIC_FAILURE,
      })
    },
    [handleApiError, key],
  )

  /** Applies job updates for the current run, polling until the job is final. */
  const follow = useCallback(
    (since: number) => {
      const id = run.current
      const alive = () => run.current === id
      const onError = (err: unknown) => {
        if (alive()) fail(err)
      }
      const apply = (job: Job) => {
        if (!alive()) return
        if (job.status === 'completed' && !job.report) {
          // the start response may omit the report: fetch the full job
          poll(job.id)
          return
        }
        const next = toState(job, since)
        setState(next)
        if (next.phase === 'running') timer.current = setTimeout(() => poll(job.id), pollMs)
        else if (key) writePending(key, null)
      }
      const poll = (jobId: string) => {
        getJob(jobId).then(apply, onError)
      }
      return { apply, poll, onError }
    },
    [fail, key, pollMs],
  )

  // The latest `follow`, without restarting the pick-up below each time it changes.
  const follower = useRef(follow)
  useEffect(() => {
    follower.current = follow
  }, [follow])

  // Picks up a job left running when the page was last closed.
  useEffect(() => {
    const pending = key ? readPending(key) : null
    if (pending) follower.current(pending.since).poll(pending.id)
    return cancel
  }, [key, cancel])

  const start = useCallback(async () => {
    cancel()
    const since = Date.now()
    const { apply, onError } = follow(since)
    const meta = resume?.meta()
    if (key) writePending(key, null)
    setState({ phase: 'running', status: 'queued', since })
    try {
      const job = await startJob()
      // Remembered even if the page has been left while the request was in flight.
      if (key) writePending(key, { id: job.id, since, meta })
      apply(job)
    } catch (err) {
      onError(err)
    }
  }, [cancel, follow, key, resume, startJob])

  return { state, start }
}
