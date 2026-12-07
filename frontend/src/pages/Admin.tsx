import { useCallback, useEffect, useState } from 'react'
import { getAdminUsers, getAudit } from '../api/client'
import type { AllowedUser, AuditEntry } from '../api/client'
import { useAuth } from '../auth/AuthContext'

/** `2026-12-07T10:30:00+00:00` -> `2026-12-07 10:30 UTC`, the same wherever the viewer is. */
const when = (at: string) => {
  const date = new Date(at)
  return Number.isNaN(date.getTime()) ? at : `${date.toISOString().slice(0, 16).replace('T', ' ')} UTC`
}

export default function Admin() {
  const { state, handleApiError } = useAuth()
  const [users, setUsers] = useState<AllowedUser[] | null>(null)
  const [entries, setEntries] = useState<AuditEntry[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(
    () =>
      Promise.all([getAdminUsers(), getAudit()]).then(
        ([found, audit]) => {
          setUsers(found.users)
          setEntries(audit.entries)
          setError(null)
        },
        (err: unknown) => {
          handleApiError(err)
          setError(err instanceof Error && err.message ? err.message : 'Something went wrong. Please try again.')
        },
      ),
    [handleApiError],
  )

  useEffect(() => {
    void load()
  }, [load])

  const me = state.status === 'signedIn' ? state.email.toLowerCase() : ''

  return (
    <section className="page">
      <h1>Admin</h1>
      {error && (
        <div className="card" role="alert">
          <p>{error}</p>
          <button type="button" className="secondary" onClick={() => void load()}>
            Try again
          </button>
        </div>
      )}
      {users === null || entries === null ? (
        !error && <p className="muted">Loading…</p>
      ) : (
        <>
          <section className="card" aria-labelledby="admin-users">
            <h2 id="admin-users">Allowed users</h2>
            {users.length === 0 ? (
              <p className="muted empty">Nobody is on the Allow list.</p>
            ) : (
              <div className="table-scroll">
                <table className="ranked" aria-label="Allowed users">
                  <thead>
                    <tr>
                      <th scope="col">Email</th>
                      <th scope="col">Role</th>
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
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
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
        </>
      )}
    </section>
  )
}
