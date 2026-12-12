import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { NavLink } from 'react-router-dom'
import { addAdminUser, ApiError, getAdminUsers, getAudit, removeAdminUser, setUserAdmin } from '../../api/client'
import type { AllowedUser, AuditEntry } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'

/** `2026-12-07T10:30:00+00:00` -> `2026-12-07 10:30 UTC`, the same wherever the viewer is. */
const when = (at: string) => {
  const date = new Date(at)
  return Number.isNaN(date.getTime()) ? at : `${date.toISOString().slice(0, 16).replace('T', ' ')} UTC`
}

/** What the person is told when an add is refused; the backend message is the fallback. */
function addMessage(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.code === 'ALREADY_ON_LIST') return 'That email is already on the list.'
    if (err.status === 422 || err.code === 'VALIDATION_ERROR' || err.code === 'INVALID_EMAIL') {
      return 'Enter a valid email address.'
    }
  }
  return err instanceof Error && err.message ? err.message : 'Something went wrong. Please try again.'
}

/** The two Admin pages: each loads only what it shows. */
export default function Admin({ view }: { view: 'users' | 'audit' }) {
  const { state, handleApiError } = useAuth()
  const [users, setUsers] = useState<AllowedUser[] | null>(null)
  const [entries, setEntries] = useState<AuditEntry[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [email, setEmail] = useState('')
  const [makeAdmin, setMakeAdmin] = useState(false)
  const [busy, setBusy] = useState(false)
  const [addError, setAddError] = useState<string | null>(null)
  const [acting, setActing] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)

  const load = useCallback(
    () =>
      (view === 'users'
        ? getAdminUsers().then((found) => setUsers(found.users))
        : getAudit().then((audit) => setEntries(audit.entries))
      ).then(
        () => setError(null),
        (err: unknown) => {
          handleApiError(err)
          setError(err instanceof Error && err.message ? err.message : 'Something went wrong. Please try again.')
        },
      ),
    [handleApiError, view],
  )

  useEffect(() => {
    void load()
  }, [load])

  const add = (e: FormEvent) => {
    e.preventDefault()
    if (busy) return
    const sent = email.trim()
    setAddError(null)
    setBusy(true)
    addAdminUser(sent, makeAdmin)
      .then(
        () => {
          // Keep anything typed while the request was out.
          setEmail((t) => (t.trim() === sent ? '' : t))
          setMakeAdmin(false)
          return load()
        },
        (err: unknown) => {
          handleApiError(err)
          setAddError(addMessage(err))
        },
      )
      .finally(() => setBusy(false))
  }

  /** Run one row action; the buttons stay disabled until it and the reload are done. */
  const act = (request: () => Promise<unknown>) => {
    if (acting) return
    setActionError(null)
    setActing(true)
    request()
      .then(load, (err: unknown) => {
        handleApiError(err)
        setActionError(addMessage(err))
        // Someone else already removed that person: refresh so the stale row goes.
        if (err instanceof ApiError && err.code === 'NOT_FOUND') return load()
      })
      .finally(() => setActing(false))
  }

  const remove = (u: AllowedUser) => {
    if (!window.confirm(`Remove ${u.email} from the Allow list? They lose access straight away.`)) return
    act(() => removeAdminUser(u.email))
  }

  const setAdmin = (u: AllowedUser, isAdmin: boolean) => {
    if (!isAdmin && !window.confirm(`Revoke the Administrator role from ${u.email}?`)) return
    act(() => setUserAdmin(u.email, isAdmin))
  }

  const me = state.status === 'signedIn' ? state.email.toLowerCase() : ''

  return (
    <section className="page">
      <h1>Admin</h1>
      <nav className="chips admin-tabs" aria-label="Admin pages">
        <NavLink to="/admin/users">Users</NavLink>
        <NavLink to="/admin/audit">Audit</NavLink>
      </nav>
      {error && (
        <div className="card" role="alert">
          <p>{error}</p>
          <button type="button" className="secondary" onClick={() => void load()}>
            Try again
          </button>
        </div>
      )}
      {(view === 'users' ? users : entries) === null && !error && <p className="muted">Loading…</p>}
      {view === 'users' && users !== null && (
        <>
          <section className="card" aria-labelledby="admin-add">
            <h2 id="admin-add">Add a person</h2>
            {addError && <p role="alert">{addError}</p>}
            <form className="add-symbol" onSubmit={add} noValidate>
              <label>
                Email
                <input
                  type="text"
                  inputMode="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  autoComplete="off"
                />
              </label>
              <label className="check">
                <input type="checkbox" checked={makeAdmin} onChange={(e) => setMakeAdmin(e.target.checked)} />
                Administrator
              </label>
              <button type="submit" disabled={busy}>
                Add
              </button>
            </form>
          </section>
          <section className="card" aria-labelledby="admin-users">
            <h2 id="admin-users">Allowed users</h2>
            {actionError && <p role="alert">{actionError}</p>}
            {users.length === 0 ? (
              <p className="muted empty">Nobody is on the Allow list.</p>
            ) : (
              <div className="table-scroll">
                <table className="ranked" aria-label="Allowed users">
                  <thead>
                    <tr>
                      <th scope="col">Email</th>
                      <th scope="col">Role</th>
                      <th scope="col">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {users.map((u) => (
                      <tr key={u.email}>
                        <th scope="row">
                          {u.email}
                          {u.email.toLowerCase() === me && <small className="muted"> (you)</small>}
                        </th>
                        <td>{u.is_admin ? <span className="badge">Administrator</span> : null}</td>
                        <td>
                          {u.email.toLowerCase() !== me && (
                            <>
                              <button type="button" className="secondary" disabled={acting} onClick={() => remove(u)}>
                                Remove
                              </button>{' '}
                              <button
                                type="button"
                                className="secondary"
                                disabled={acting}
                                onClick={() => setAdmin(u, !u.is_admin)}
                              >
                                {u.is_admin ? 'Revoke admin' : 'Grant admin'}
                              </button>
                            </>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
      {view === 'audit' && entries !== null && (
        <section className="card" aria-labelledby="admin-audit">
          <h2 id="admin-audit">Access audit</h2>
          {entries.length === 0 ? (
            <p className="muted empty">No access changes have been recorded yet.</p>
          ) : (
            <div className="table-scroll">
              <table className="ranked" aria-label="Access audit">
                <thead>
                  <tr>
                    {['Time', 'Actor', 'Action', 'Target'].map((h) => (
                      <th scope="col" key={h}>
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {entries.map((e) => (
                    <tr key={e.id}>
                      <td>{when(e.at)}</td>
                      <td>{e.actor}</td>
                      <td>{e.action}</td>
                      <td>{e.target}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </section>
  )
}
