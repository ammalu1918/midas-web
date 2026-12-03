import { describe, expect, it } from 'vitest'
import { http, HttpResponse } from 'msw'
import { server } from '../test/server'
import { ApiError, getMe, logout } from './client'

describe('api client', () => {
  it('parses the error shape into ApiError', async () => {
    server.use(
      http.get('/api/me', () =>
        HttpResponse.json({ error: { code: 'unauthorized', message: 'Sign in first' } }, { status: 401 }),
      ),
    )
    const err = await getMe().catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ code: 'unauthorized', message: 'Sign in first', status: 401 })
  })

  it('sends X-Requested-With on non-GET requests', async () => {
    let header: string | null = null
    server.use(
      http.post('/auth/logout', ({ request }) => {
        header = request.headers.get('X-Requested-With')
        return new HttpResponse(null, { status: 204 })
      }),
    )
    await logout()
    expect(header).toBe('midas-web')
  })
})
