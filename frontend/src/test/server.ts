import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'

// Pages with price charts ask for closes; without a handler of their own, tests get none configured.
export const server = setupServer(
  http.get('/api/momentum-week', () => HttpResponse.json({ configured: false, weeks: [], problem: null })),
  http.get('/api/watchlist/quotes', () => HttpResponse.json({ quotes: {} })),
  // The index bar is on every page.
  http.get('/api/market', () =>
    HttpResponse.json({ configured: false, as_of: null, indices: [], gainers: [], losers: [], stale: false }),
  ),
  http.get('/api/stocks/:symbol/prices', ({ params }) =>
    HttpResponse.json({ configured: false, symbol: params.symbol, closes: [], stale: false, problem: null }),
  ),
)
