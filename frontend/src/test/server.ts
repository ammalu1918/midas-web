import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'

// Pages with price charts ask for closes; without a handler of their own, tests get none configured.
export const server = setupServer(
  http.get('/api/stocks/:symbol/prices', ({ params }) =>
    HttpResponse.json({ configured: false, symbol: params.symbol, closes: [], stale: false, problem: null }),
  ),
)
