import { afterEach, describe, expect, it, vi } from 'vitest'
import { useEffect } from 'react'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Navigate, Route, Routes } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from '../test/server'
import App from '../App'
import { AuthProvider, useAuth } from '../auth/AuthContext'
import { getAdminUsers } from '../api/client'
import RequireAdmin from '../components/RequireAdmin'
import RequireAuth from '../components/RequireAuth'
import Shell from '../components/Shell'

const signedOut = () =>
  http.get('/api/me', () =>
    HttpResponse.json({ error: { code: 'UNAUTHENTICATED', message: 'Not signed in' } }, { status: 401 }),
  )
const me = (is_admin?: boolean) =>
  http.get('/api/me', () =>
    HttpResponse.json(is_admin === undefined ? { email: 'a@example.com' } : { email: 'a@example.com', is_admin }),
  )
const forbidden = () =>
  HttpResponse.json({ error: { code: 'FORBIDDEN', message: 'Administrators only.' } }, { status: 403 })

// What the pages behind the admin route and the weekly page ask for.
const quietPages = () => [
  http.get('/api/models', () => HttpResponse.json({ allowed: [], default: '', default_analyst: '' })),
  http.get('/api/admin/users', () => HttpResponse.json({ users: [] })),
  http.get('/api/admin/audit', () => HttpResponse.json({ entries: [] })),
]

const adminRequests: string[] = []
function trackAdminRequests() {
  server.events.on('request:start', ({ request }) => {
    const { pathname } = new URL(request.url)
    if (pathname.startsWith('/api/admin/')) adminRequests.push(`${request.method} ${pathname}`)
  })
}
afterEach(() => {
  server.events.removeAllListeners()
  adminRequests.length = 0
})

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

describe('admin page access', () => {
  it('gives an Administrator an Admin menu that opens Users and Audit', async () => {
    server.use(me(true), ...quietPages())
    renderAt('/weekly')
    const menu = await screen.findByRole('button', { name: /Admin/ })
    expect(menu).toHaveAttribute('aria-expanded', 'false')
    const nav = within(screen.getByRole('navigation', { name: 'Main' }))
    expect(nav.queryByRole('link', { name: 'Users' })).not.toBeInTheDocument()
    await userEvent.click(menu)
    expect(nav.getByRole('link', { name: 'Audit' })).toHaveAttribute('href', '/admin/audit')
    await userEvent.click(menu)
    expect(nav.queryByRole('link', { name: 'Users' })).not.toBeInTheDocument()
    await userEvent.click(menu)
    await userEvent.click(nav.getByRole('link', { name: 'Users' }))
    expect(await screen.findByRole('heading', { name: 'Allowed users' })).toBeInTheDocument()
  })

  it('keeps the menu open on an admin page and loads only what that page shows', async () => {
    trackAdminRequests()
    server.use(me(true), ...quietPages())
    renderAt('/admin/audit')
    expect(await screen.findByRole('heading', { name: 'Access audit' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Allowed users' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Admin/ })).toHaveAttribute('aria-expanded', 'true')
    expect(adminRequests).toEqual(['GET /api/admin/audit'])
  })

  it('sends /admin to the Users page, which links to Audit', async () => {
    server.use(me(true), ...quietPages())
    renderAt('/admin')
    expect(await screen.findByRole('heading', { name: 'Allowed users' })).toBeInTheDocument()
    await userEvent.click(within(screen.getByRole('navigation', { name: 'Admin pages' })).getByRole('link', { name: 'Audit' }))
    expect(await screen.findByRole('heading', { name: 'Access audit' })).toBeInTheDocument()
  })

  it('links the icon straight to Users when the sidebar is collapsed', async () => {
    server.use(me(true), ...quietPages())
    renderAt('/weekly')
    await userEvent.click(await screen.findByRole('button', { name: 'Collapse menu' }))
    expect(screen.getByRole('link', { name: /Admin/ })).toHaveAttribute('href', '/admin/users')
    localStorage.clear()
  })

  it('redirects a non-administrator from both admin pages, with no admin request', async () => {
    trackAdminRequests()
    for (const path of ['/admin/users', '/admin/audit']) {
      server.use(me(false), ...quietPages())
      const view = renderAt(path)
      expect(await screen.findByRole('heading', { name: 'Weekly top 10' })).toBeInTheDocument()
      view.unmount()
    }
    expect(adminRequests).toEqual([])
  })

  it('gives a non-administrator no Admin link', async () => {
    server.use(me(false), ...quietPages())
    renderAt('/weekly')
    expect(await screen.findByRole('heading', { name: 'Weekly top 10' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Admin/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Admin/ })).not.toBeInTheDocument()
  })

  it('treats a /api/me without is_admin as non-administrator', async () => {
    server.use(me(), ...quietPages())
    renderAt('/weekly')
    expect(await screen.findByRole('heading', { name: 'Weekly top 10' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Admin/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Admin/ })).not.toBeInTheDocument()
  })

  it('redirects a non-administrator from /admin to the Weekly page, signed in, with no admin request', async () => {
    trackAdminRequests()
    server.use(me(false), ...quietPages())
    renderAt('/admin')
    expect(await screen.findByRole('heading', { name: 'Weekly top 10' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Admin' })).not.toBeInTheDocument()
    expect(screen.getByText('a@example.com')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Sign out' })).toBeInTheDocument()
    expect(adminRequests).toEqual([])
  })

  it('sends a signed-out visitor to /admin to the sign-in screen', async () => {
    trackAdminRequests()
    server.use(signedOut(), ...quietPages())
    renderAt('/admin')
    expect(await screen.findByRole('link', { name: 'Sign in with Google' })).toBeInTheDocument()
    expect(adminRequests).toEqual([])
  })

  it('carries the error through the whole redirect chain from /admin to the sign-in screen', async () => {
    server.use(signedOut(), ...quietPages())
    renderAt('/admin?error=not_allowed')
    expect(await screen.findByText('This Google account is not allowed.')).toBeInTheDocument()
  })
})

describe('admin page lists', () => {
  const users = [
    { email: 'a@example.com', is_admin: true },
    { email: 'b@example.com', is_admin: false },
    { email: 'c@example.com', is_admin: true },
  ]
  const entries = [
    { id: 2, actor: 'a@example.com', action: 'remove', target: 'old@example.com', at: '2026-12-07T10:30:00+00:00' },
    { id: 1, actor: 'cli', action: 'add', target: 'b@example.com', at: '2026-12-06T09:05:00+00:00' },
  ]
  const lists = (u: unknown[], e: unknown[]) => [
    http.get('/api/admin/users', () => HttpResponse.json({ users: u })),
    http.get('/api/admin/audit', () => HttpResponse.json({ entries: e })),
  ]
  const usersTable = () => within(screen.getByRole('table', { name: 'Allowed users' }))
  const auditTable = () => within(screen.getByRole('table', { name: 'Access audit' }))

  it('renders the Allow list with an Administrator marker and the Access audit with time, actor, action, target', async () => {
    server.use(me(true), http.get('/api/models', () => HttpResponse.json({ allowed: [], default: '', default_analyst: '' })), ...lists(users, entries))
    renderAt('/admin/users')
    expect(await screen.findByText('b@example.com', { selector: 'th' })).toBeInTheDocument()
    expect(usersTable().getAllByRole('row')).toHaveLength(4)
    const rowOf = (email: string) => usersTable().getByRole('row', { name: new RegExp(email) })
    expect(within(rowOf('c@example.com')).getByText('Administrator')).toBeInTheDocument()
    expect(within(rowOf('b@example.com')).queryByText('Administrator')).not.toBeInTheDocument()

    await userEvent.click(within(screen.getByRole('navigation', { name: 'Admin pages' })).getByRole('link', { name: 'Audit' }))
    await screen.findByRole('table', { name: 'Access audit' })
    const audit = auditTable().getAllByRole('row')
    expect(audit).toHaveLength(3)
    expect(within(audit[1]).getAllByRole('cell').map((c) => c.textContent)).toEqual([
      '2026-12-07 10:30 UTC',
      'a@example.com',
      'remove',
      'old@example.com',
    ])
    expect(within(audit[2]).getAllByRole('cell').map((c) => c.textContent)).toEqual([
      '2026-12-06 09:05 UTC',
      'cli',
      'add',
      'b@example.com',
    ])
  })

  it('gives the own row no Remove or Revoke admin button, whatever the letter case', async () => {
    server.use(
      http.get('/api/me', () => HttpResponse.json({ email: 'A@Example.com', is_admin: true })),
      ...lists(users, []),
    )
    renderAt('/admin')
    await screen.findByText('c@example.com', { selector: 'th' })
    const own = usersTable().getByRole('row', { name: /^a@example\.com/ })
    expect(within(own).queryByRole('button')).not.toBeInTheDocument()
    expect(within(own).getByText('Administrator')).toBeInTheDocument()
    expect(within(own).queryByRole('button', { name: /Remove|Revoke/ })).not.toBeInTheDocument()
    // Other people's rows do have them now.
    expect(screen.getAllByRole('button', { name: /Remove/ })).toHaveLength(2)
  })

  it('shows an empty state for an empty audit and an empty Allow list', async () => {
    server.use(me(true), ...lists([], []))
    renderAt('/admin/users')
    expect(await screen.findByText('Nobody is on the Allow list.')).toBeInTheDocument()
    await userEvent.click(within(screen.getByRole('navigation', { name: 'Admin pages' })).getByRole('link', { name: 'Audit' }))
    expect(await screen.findByText('No access changes have been recorded yet.')).toBeInTheDocument()
    expect(screen.queryByRole('table', { name: 'Access audit' })).not.toBeInTheDocument()
  })

  it('gives the audit no edit, delete, export, search or paging controls', async () => {
    server.use(me(true), ...lists(users, entries))
    renderAt('/admin/audit')
    await screen.findByRole('table', { name: 'Access audit' })
    const audit = screen.getByRole('region', { name: 'Access audit' })
    expect(within(audit).queryByRole('button')).not.toBeInTheDocument()
    expect(within(audit).queryByRole('link')).not.toBeInTheDocument()
    expect(within(audit).queryByRole('textbox')).not.toBeInTheDocument()
    expect(within(audit).queryByRole('searchbox')).not.toBeInTheDocument()
  })

  it('hands a 403 FORBIDDEN to the sign-in state: link hidden, redirected to Weekly, still signed in', async () => {
    server.use(
      me(true),
      http.get('/api/models', () => HttpResponse.json({ allowed: [], default: '', default_analyst: '' })),
      http.get('/api/admin/users', forbidden),
      http.get('/api/admin/audit', forbidden),
    )
    renderAt('/admin')
    expect(await screen.findByRole('heading', { name: 'Weekly top 10' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Admin/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Admin/ })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Sign out' })).toBeInTheDocument()
  })

  it('shows an error message when the lists cannot be loaded', async () => {
    server.use(
      me(true),
      http.get('/api/admin/users', () =>
        HttpResponse.json({ error: { code: 'INTERNAL', message: 'Boom.' } }, { status: 500 }),
      ),
      http.get('/api/admin/audit', () => HttpResponse.json({ entries: [] })),
    )
    renderAt('/admin')
    expect(await screen.findByRole('alert')).toHaveTextContent('Boom.')
  })
})

describe('admin page add form', () => {
  const entry = (id: number, target: string) => ({
    id,
    actor: 'a@example.com',
    action: 'add',
    target,
    at: '2026-12-07T10:30:00+00:00',
  })
  const conflict = () =>
    HttpResponse.json({ error: { code: 'ALREADY_ON_LIST', message: 'already on the list' } }, { status: 409 })
  const invalid = () =>
    HttpResponse.json({ error: { code: 'VALIDATION_ERROR', message: 'value is not a valid email address' } }, { status: 422 })

  /** A backend that remembers what was added, so the reload shows it. */
  function backend(post: (body: { email: string; is_admin: boolean }) => Response | void = () => undefined) {
    const users = [{ email: 'a@example.com', is_admin: true }]
    const entries = [entry(1, 'a@example.com')]
    const bodies: unknown[] = []
    server.use(
      me(true),
      http.get('/api/admin/users', () => HttpResponse.json({ users })),
      http.get('/api/admin/audit', () => HttpResponse.json({ entries })),
      http.post('/api/admin/users', async ({ request }) => {
        const body = (await request.json()) as { email: string; is_admin: boolean }
        bodies.push(body)
        const refusal = post(body)
        if (refusal) return refusal
        users.push({ email: body.email.trim().toLowerCase(), is_admin: body.is_admin })
        entries.unshift(entry(entries.length + 1, body.email.trim().toLowerCase()))
        return HttpResponse.json(users[users.length - 1], { status: 201 })
      }),
    )
    return bodies
  }
  const emailBox = () => screen.findByRole('textbox', { name: /Email/ })

  it('adds a person: sends the email as a non-administrator, clears the form and refreshes the list and audit', async () => {
    trackAdminRequests()
    const bodies = backend()
    renderAt('/admin')
    await userEvent.type(await emailBox(), 'new@x.com')
    adminRequests.length = 0
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))
    expect(await screen.findByText('new@x.com', { selector: 'th' })).toBeInTheDocument()
    expect(bodies).toEqual([{ email: 'new@x.com', is_admin: false }])
    expect(screen.getByRole('textbox', { name: /Email/ })).toHaveValue('')
    expect(screen.getByRole('checkbox', { name: 'Administrator' })).not.toBeChecked()
    expect(
      within(screen.getByRole('table', { name: 'Allowed users' })).getByRole('row', { name: /new@x\.com/ }),
    ).not.toHaveTextContent('Administrator')
    expect(adminRequests).toEqual(['POST /api/admin/users', 'GET /api/admin/users'])
    // The audit page asks again, so the new entry is there.
    await userEvent.click(within(screen.getByRole('navigation', { name: 'Admin pages' })).getByRole('link', { name: 'Audit' }))
    await screen.findByRole('table', { name: 'Access audit' })
    expect(within(screen.getByRole('table', { name: 'Access audit' })).getAllByRole('row')[1]).toHaveTextContent('new@x.com')
  })

  it('adds a person as an Administrator when the box is ticked', async () => {
    const bodies = backend()
    renderAt('/admin')
    await userEvent.type(await emailBox(), '  New@X.com ')
    await userEvent.click(screen.getByRole('checkbox', { name: 'Administrator' }))
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))
    await screen.findByText('new@x.com', { selector: 'th' })
    const row = within(screen.getByRole('table', { name: 'Allowed users' })).getByRole('row', { name: /new@x\.com/ })
    expect(bodies).toEqual([{ email: 'New@X.com', is_admin: true }])
    expect(within(row).getByText('Administrator')).toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: /Email/ })).toHaveValue('')
    expect(screen.getByRole('checkbox', { name: 'Administrator' })).not.toBeChecked()
  })

  it('says "already on the list" on a 409 ALREADY_ON_LIST, keeps the typed email and changes nothing', async () => {
    backend(conflict)
    renderAt('/admin')
    await userEvent.type(await emailBox(), 'a@example.com')
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/already on the list/i)
    expect(screen.getByRole('textbox', { name: /Email/ })).toHaveValue('a@example.com')
    expect(within(screen.getByRole('table', { name: 'Allowed users' })).getAllByRole('row')).toHaveLength(2)
  })

  it('shows an invalid-email message on a 422 and keeps the typed email', async () => {
    backend(invalid)
    renderAt('/admin')
    await userEvent.type(await emailBox(), 'not-an-email')
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/valid email/i)
    expect(screen.getByRole('textbox', { name: /Email/ })).toHaveValue('not-an-email')
    expect(within(screen.getByRole('table', { name: 'Allowed users' })).getAllByRole('row')).toHaveLength(2)
  })

  it('clears an earlier error when the next add succeeds', async () => {
    let first = true
    backend(() => {
      if (first) {
        first = false
        return conflict()
      }
    })
    renderAt('/admin')
    await userEvent.type(await emailBox(), 'a@example.com')
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))
    await screen.findByRole('alert')
    await userEvent.clear(screen.getByRole('textbox', { name: /Email/ }))
    await userEvent.type(screen.getByRole('textbox', { name: /Email/ }), 'new@x.com')
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))
    expect(await screen.findByText('new@x.com', { selector: 'th' })).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('disables Add while sending so a double click sends one request', async () => {
    let release = () => {}
    const gate = new Promise<void>((resolve) => {
      release = resolve
    })
    const bodies = backend()
    server.use(
      http.post('/api/admin/users', async ({ request }) => {
        bodies.push(await request.json())
        await gate
        return HttpResponse.json({ email: 'new@x.com', is_admin: false }, { status: 201 })
      }),
    )
    renderAt('/admin')
    await userEvent.type(await emailBox(), 'new@x.com')
    const add = screen.getByRole('button', { name: 'Add' })
    await userEvent.click(add)
    await waitFor(() => expect(add).toBeDisabled())
    await userEvent.click(add)
    release()
    await waitFor(() => expect(add).toBeEnabled())
    expect(bodies).toHaveLength(1)
  })

  it('hands a 403 from the add to the sign-in state', async () => {
    backend(() => forbidden())
    renderAt('/admin')
    await userEvent.type(await emailBox(), 'new@x.com')
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))
    expect(await screen.findByRole('heading', { name: 'Weekly top 10' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Admin/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Admin/ })).not.toBeInTheDocument()
  })

  it('shows an error when the reload after a successful add fails', async () => {
    backend()
    renderAt('/admin')
    await userEvent.type(await emailBox(), 'new@x.com')
    server.use(
      http.get('/api/admin/users', () =>
        HttpResponse.json({ error: { code: 'INTERNAL', message: 'The list is down.' } }, { status: 500 }),
      ),
    )
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('The list is down.')
  })
})

describe('admin page row actions', () => {
  const refusal = (code: string, message: string) =>
    HttpResponse.json({ error: { code, message } }, { status: 409 })
  const usersTable = () => within(screen.getByRole('table', { name: 'Allowed users' }))
  const rowOf = (email: string) => usersTable().getByRole('row', { name: new RegExp(`^${email}`) })

  /** A backend that remembers removals and role changes, so the reload shows them. */
  function backend(refuse: () => Response | void = () => undefined) {
    let users = [
      { email: 'a@example.com', is_admin: true },
      { email: 'b@example.com', is_admin: false },
      { email: 'c@example.com', is_admin: true },
    ]
    const sent: string[] = []
    let gets = 0
    server.use(
      me(true),
      http.get('/api/admin/users', () => {
        gets += 1
        return HttpResponse.json({ users })
      }),
      http.get('/api/admin/audit', () => HttpResponse.json({ entries: [] })),
      http.delete('/api/admin/users/:email', ({ params }) => {
        const target = decodeURIComponent(String(params.email))
        sent.push(`DELETE ${target}`)
        const refused = refuse()
        if (refused) return refused
        users = users.filter((u) => u.email !== target)
        return HttpResponse.json({ email: target })
      }),
      http.put('/api/admin/users/:email/admin', async ({ params, request }) => {
        const target = decodeURIComponent(String(params.email))
        const body = (await request.json()) as { is_admin: boolean }
        sent.push(`PUT ${target} ${body.is_admin}`)
        const refused = refuse()
        if (refused) return refused
        users = users.map((u) => (u.email === target ? { ...u, is_admin: body.is_admin } : u))
        return HttpResponse.json({ email: target, is_admin: body.is_admin })
      }),
    )
    return { sent, gets: () => gets }
  }
  const open = async () => {
    renderAt('/admin')
    await screen.findByText('c@example.com', { selector: 'th' })
  }

  it('offers Remove and Revoke admin on an Administrator, Remove and Grant admin on a non-administrator, nothing on the own row', async () => {
    backend()
    await open()
    expect(within(rowOf('c@example.com')).getByRole('button', { name: /Remove/ })).toBeInTheDocument()
    expect(within(rowOf('c@example.com')).getByRole('button', { name: /Revoke admin/ })).toBeInTheDocument()
    expect(within(rowOf('c@example.com')).queryByRole('button', { name: /Grant admin/ })).not.toBeInTheDocument()
    expect(within(rowOf('b@example.com')).getByRole('button', { name: /Remove/ })).toBeInTheDocument()
    expect(within(rowOf('b@example.com')).getByRole('button', { name: /Grant admin/ })).toBeInTheDocument()
    expect(within(rowOf('b@example.com')).queryByRole('button', { name: /Revoke admin/ })).not.toBeInTheDocument()
    expect(within(rowOf('a@example.com')).queryByRole('button')).not.toBeInTheDocument()
  })

  describe('with a confirmation dialog', () => {
    afterEach(() => vi.unstubAllGlobals())

    it('sends nothing when removing is cancelled, and removes and refreshes when confirmed', async () => {
      const confirm = vi.fn().mockReturnValueOnce(false).mockReturnValue(true)
      vi.stubGlobal('confirm', confirm)
      const api = backend()
      await open()
      const remove = within(rowOf('b@example.com')).getByRole('button', { name: /Remove/ })

      await userEvent.click(remove)
      expect(confirm).toHaveBeenCalledTimes(1)
      expect(confirm.mock.calls[0][0]).toContain('b@example.com')
      expect(api.sent).toEqual([])
      expect(screen.getByText('b@example.com', { selector: 'th' })).toBeInTheDocument()

      const gets = api.gets()
      await userEvent.click(remove)
      await waitFor(() => expect(screen.queryByText('b@example.com', { selector: 'th' })).not.toBeInTheDocument())
      expect(api.sent).toEqual(['DELETE b@example.com'])
      expect(api.gets()).toBeGreaterThan(gets)
    })

    it('sends nothing when revoking is cancelled, and revokes and refreshes when confirmed', async () => {
      const confirm = vi.fn().mockReturnValueOnce(false).mockReturnValue(true)
      vi.stubGlobal('confirm', confirm)
      const api = backend()
      await open()
      const revoke = within(rowOf('c@example.com')).getByRole('button', { name: /Revoke admin/ })

      await userEvent.click(revoke)
      expect(confirm.mock.calls[0][0]).toContain('c@example.com')
      expect(api.sent).toEqual([])
      expect(within(rowOf('c@example.com')).getByText('Administrator')).toBeInTheDocument()

      await userEvent.click(revoke)
      await waitFor(() => expect(within(rowOf('c@example.com')).queryByText('Administrator')).not.toBeInTheDocument())
      expect(api.sent).toEqual(['PUT c@example.com false'])
    })

    it('grants without asking for confirmation', async () => {
      const confirm = vi.fn().mockReturnValue(true)
      vi.stubGlobal('confirm', confirm)
      const api = backend()
      await open()
      await userEvent.click(within(rowOf('b@example.com')).getByRole('button', { name: /Grant admin/ }))
      await waitFor(() => expect(within(rowOf('b@example.com')).getByText('Administrator')).toBeInTheDocument())
      expect(confirm).not.toHaveBeenCalled()
      expect(api.sent).toEqual(['PUT b@example.com true'])
    })

    it.each([
      ['LAST_ADMIN', 'You cannot remove the last administrator.'],
      ['SELF_CHANGE', 'You cannot remove yourself or revoke your own administrator role.'],
    ])('shows the message of a 409 %s, keeps the list and stays signed in', async (code, message) => {
      vi.stubGlobal('confirm', vi.fn().mockReturnValue(true))
      const api = backend(() => refusal(code, message))
      await open()
      await userEvent.click(within(rowOf('c@example.com')).getByRole('button', { name: /Remove/ }))
      expect(await screen.findByRole('alert')).toHaveTextContent(message)
      expect(api.sent).toEqual(['DELETE c@example.com'])
      expect(usersTable().getAllByRole('row')).toHaveLength(4)
      expect(screen.getByRole('heading', { name: 'Admin' })).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Sign out' })).toBeInTheDocument()
      // The buttons come back so the person can carry on.
      expect(within(rowOf('c@example.com')).getByRole('button', { name: /Remove/ })).toBeEnabled()
    })

    it('reloads the lists after a NOT_FOUND so the person someone else already removed disappears', async () => {
      vi.stubGlobal('confirm', vi.fn().mockReturnValue(true))
      backend()
      await open()
      server.use(
        http.delete('/api/admin/users/:email', () =>
          HttpResponse.json({ error: { code: 'NOT_FOUND', message: 'That person is not on the list.' } }, { status: 404 }),
        ),
        http.get('/api/admin/users', () =>
          HttpResponse.json({
            users: [
              { email: 'a@example.com', is_admin: true },
              { email: 'c@example.com', is_admin: true },
            ],
          }),
        ),
      )
      await userEvent.click(within(rowOf('b@example.com')).getByRole('button', { name: /Remove/ }))
      await waitFor(() => expect(screen.queryByText('b@example.com', { selector: 'th' })).not.toBeInTheDocument())
      expect(await screen.findByRole('alert')).toHaveTextContent('That person is not on the list.')
      expect(screen.getByRole('button', { name: 'Sign out' })).toBeInTheDocument()
    })

    it('shows the message of a refused role change too', async () => {
      vi.stubGlobal('confirm', vi.fn().mockReturnValue(true))
      backend(() => refusal('LAST_ADMIN', 'The last administrator cannot be revoked.'))
      await open()
      await userEvent.click(within(rowOf('c@example.com')).getByRole('button', { name: /Revoke admin/ }))
      expect(await screen.findByRole('alert')).toHaveTextContent('The last administrator cannot be revoked.')
      expect(within(rowOf('c@example.com')).getByText('Administrator')).toBeInTheDocument()
    })

    it('disables the row buttons while a request is out so a double click sends one request', async () => {
      vi.stubGlobal('confirm', vi.fn().mockReturnValue(true))
      let release = () => {}
      const gate = new Promise<void>((resolve) => {
        release = resolve
      })
      const api = backend()
      server.use(
        http.delete('/api/admin/users/:email', async ({ params }) => {
          api.sent.push(`DELETE ${decodeURIComponent(String(params.email))}`)
          await gate
          return HttpResponse.json({ email: 'b@example.com' })
        }),
      )
      await open()
      const row = rowOf('b@example.com')
      const remove = within(row).getByRole('button', { name: /Remove/ })
      const grant = within(row).getByRole('button', { name: /Grant admin/ })
      await userEvent.click(remove)
      await waitFor(() => expect(remove).toBeDisabled())
      expect(grant).toBeDisabled()
      await userEvent.click(remove)
      release()
      await waitFor(() => expect(remove).toBeEnabled())
      expect(api.sent).toEqual(['DELETE b@example.com'])
    })

    it('hands a 401 from an action to the sign-in state', async () => {
      vi.stubGlobal('confirm', vi.fn().mockReturnValue(true))
      backend(() =>
        HttpResponse.json({ error: { code: 'UNAUTHENTICATED', message: 'Not signed in' } }, { status: 401 }),
      )
      await open()
      await userEvent.click(within(rowOf('b@example.com')).getByRole('button', { name: /Remove/ }))
      expect(await screen.findByRole('link', { name: 'Sign in with Google' })).toBeInTheDocument()
    })
  })
})

describe('a 403 FORBIDDEN from an admin call', () => {
  // The admin page itself comes later; this stands in for it, inside the real guards and shell.
  function AdminCall() {
    const { handleApiError } = useAuth()
    useEffect(() => {
      getAdminUsers().catch(handleApiError)
    }, [handleApiError])
    return <h1>Admin</h1>
  }

  it('hides the Admin link and redirects to the Weekly page, still signed in', async () => {
    server.use(me(true), http.get('/api/admin/users', forbidden), ...quietPages().slice(0, 1))
    render(
      <MemoryRouter initialEntries={['/admin']}>
        <AuthProvider>
          <Routes>
            <Route element={<RequireAuth />}>
              <Route element={<Shell />}>
                <Route path="/" element={<Navigate to="/weekly" replace />} />
                <Route path="/weekly" element={<h1>Weekly top 10</h1>} />
                <Route element={<RequireAdmin />}>
                  <Route path="/admin" element={<AdminCall />} />
                </Route>
              </Route>
            </Route>
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    )
    expect(await screen.findByRole('heading', { name: 'Weekly top 10' })).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByRole('button', { name: /Admin/ })).not.toBeInTheDocument())
    expect(screen.queryByRole('heading', { name: 'Admin' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Sign out' })).toBeInTheDocument()
  })

  it('does not sign the person out', async () => {
    server.use(me(true), http.get('/api/admin/users', forbidden))
    function Probe() {
      const { state, handleApiError } = useAuth()
      useEffect(() => {
        getAdminUsers().catch(handleApiError)
      }, [handleApiError])
      return <p>{state.status === 'signedIn' ? (state.isAdmin ? 'admin' : 'not admin') : state.status}</p>
    }
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    )
    expect(await screen.findByText('not admin')).toBeInTheDocument()
  })
})

// Spec (admin-page): "The link and the page follow is_admin from GET /api/me."
// Any other 403 FORBIDDEN (here: deleting a report) must not take the Admin link away.
describe('admin link follows /api/me', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('keeps the Admin link when an unrelated request is refused with 403 FORBIDDEN', async () => {
    vi.stubGlobal('confirm', vi.fn().mockReturnValue(true))
    server.use(
      me(true),
      http.get('/api/reports', () =>
        HttpResponse.json({
          reports: [
            { id: 't', kind: 'ticker', symbol: 'MSFT', as_of: null, completed_at: '2026-12-02T10:00:00+00:00', picks: null, deletable: true },
          ],
        }),
      ),
      http.delete('/api/reports/t', () =>
        HttpResponse.json({ error: { code: 'FORBIDDEN', message: 'Weekly reports cannot be deleted.' } }, { status: 403 }),
      ),
    )
    renderAt('/history')
    expect(await screen.findByRole('button', { name: /Admin/ })).toBeInTheDocument()
    await userEvent.click(await screen.findByRole('button', { name: /^Delete MSFT analysis/ }))
    expect(await screen.findByText('Weekly reports cannot be deleted.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Admin/ })).toBeInTheDocument()
  })
})
