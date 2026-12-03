import { describe, expect, it } from 'vitest'
import { createElement } from 'react'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { server } from './test/server'
import App from './App'

describe('login error redirect', () => {
  it('shows not_allowed message when callback redirects to /?error=not_allowed', async () => {
    server.use(
      http.get('/api/me', () =>
        HttpResponse.json({ error: { code: 'UNAUTHENTICATED', message: 'x' } }, { status: 401 }),
      ),
    )
    render(createElement(MemoryRouter, { initialEntries: ['/?error=not_allowed'] }, createElement(App)))
    expect(await screen.findByText('This Google account is not allowed.')).toBeInTheDocument()
  })
})
