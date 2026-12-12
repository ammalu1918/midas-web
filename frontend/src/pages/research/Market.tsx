import { Link } from 'react-router-dom'
import type { Quote } from '../../api/client'
import { Change, price, useMarket, when } from '../../components/Market'

function Movers({ title, rows }: { title: string; rows: Quote[] }) {
  return (
    <section className="card">
      <h2>{title}</h2>
      {rows.length === 0 ? (
        <p className="muted">No stock qualifies yet.</p>
      ) : (
        <div className="table-scroll" role="group" aria-label={`${title} table`} tabIndex={0}>
          <table className="ranked" aria-label={title}>
            <thead>
              <tr>
                {['Ticker', 'Price', 'Change'].map((h) => (
                  <th scope="col" key={h}>
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.symbol}>
                  <th scope="row">
                    <Link to={`/stocks/${encodeURIComponent(r.symbol)}`}>{r.symbol}</Link>
                  </th>
                  <td>{price(r.price)}</td>
                  <td>
                    <Change value={r.change_pct} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

export default function Market() {
  const { data, failed } = useMarket()
  const stale = failed || data?.stale
  return (
    <div className="page">
      <h1>Market</h1>
      {!data ? (
        <p role="status">{failed ? 'Market data could not be loaded.' : 'Loading market data…'}</p>
      ) : !data.configured ? (
        <p className="muted">Market data is off: no Polygon key is configured.</p>
      ) : !data.as_of ? (
        <p role="status">Market data is not available right now. It is tried again every 15 minutes.</p>
      ) : (
        <>
          <p className="muted">
            US common stocks at $5 or more with $20M or more traded. Prices {when({ ...data, as_of: data.as_of })}; updates every
            15 minutes. Not a recommendation.
          </p>
          {stale && <p role="note">The last refresh failed, so these are older values.</p>}
          <div className="movers">
            <Movers title="Daily gainers" rows={data.gainers} />
            <Movers title="Daily losers" rows={data.losers} />
          </div>
        </>
      )}
    </div>
  )
}
