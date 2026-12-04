import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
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

/**
 * The latest finished job of each page, so that going back to a page shows its report again.
 * Held in memory by the signed-in shell: it ends with sign-out or a reload.
 */
export const FinishedJobs = createContext<Map<string, Pending> | null>(null)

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

/** What a page's running or last finished job was started with. */
export function useRememberedMeta(key: string): () => unknown {
  const finished = useContext(FinishedJobs)
  return () => (key ? (readPending(key) ?? finished?.get(key))?.meta : null)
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
  const finished = useContext(FinishedJobs)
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
        else if (key) {
          const pending = readPending(key)
          if (next.phase === 'completed' && pending?.id === job.id) finished?.set(key, pending)
          writePending(key, null)
        }
      }
      const poll = (jobId: string) => {
        getJob(jobId).then(apply, onError)
      }
      /** Shows a finished report again; anything else leaves the page as new. */
      const restore = (jobId: string) => {
        getJob(jobId).then(
          (job) => {
            if (!alive()) return
            if (job.status === 'completed' && job.report) apply(job)
            else if (key) finished?.delete(key)
          },
          (err: unknown) => {
            if (!alive()) return
            handleApiError(err)
            if (key) finished?.delete(key)
          },
        )
      }
      return { apply, poll, restore, onError }
    },
    [fail, finished, handleApiError, key, pollMs],
  )

  // The latest `follow`, without restarting the pick-up below each time it changes.
  const follower = useRef(follow)
  useEffect(() => {
    follower.current = follow
  }, [follow])

  // Picks up the job from when the page was last left.
  useEffect(() => {
    const pending = key ? readPending(key) : null
    const last = key && !pending ? finished?.get(key) : undefined
    if (pending) follower.current(pending.since).poll(pending.id)
    else if (last) follower.current(last.since).restore(last.id)
    return cancel
  }, [key, finished, cancel])

  const start = useCallback(async () => {
    cancel()
    const since = Date.now()
    const { apply, onError } = follow(since)
    const meta = resume?.meta()
    if (key) {
      writePending(key, null)
      finished?.delete(key)
    }
    setState({ phase: 'running', status: 'queued', since })
    try {
      const job = await startJob()
      // Remembered even if the page has been left while the request was in flight.
      if (key) writePending(key, { id: job.id, since, meta })
      apply(job)
    } catch (err) {
      onError(err)
    }
  }, [cancel, finished, follow, key, resume, startJob])

  return { state, start }
}
