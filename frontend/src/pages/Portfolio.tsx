import { useEffect, useState } from 'react'
import { Link, NavLink } from 'react-router-dom'
import { getPortfolio } from '../api/client'
import type { Portfolio as Data } from '../api/client'
import { useAuth } from '../auth/AuthContext'

const money = (v: number) => v.toLocaleString('en-US', { style: 'currency', currency: 'USD' })
const percent = (v: number) => `${v > 0 ? '+' : ''}${(v * 100).toFixed(2)}%`
const tone = (v: number) => (v > 0 ? 'up' : v < 0 ? 'down' : undefined)
const stock = (symbol: string) => <Link to={`/stocks/${encodeURIComponent(symbol)}`}>{symbol}</Link>

export function Table({ label, head, rows }: { label: string; head: string[]; rows: React.ReactNode }) {
  return (
    <section className="card">
      <h2>{label}</h2>
      <div className="table-scroll" role="group" aria-label={`${label} table`} tabIndex={0}>
        <table className="ranked" aria-label={label}>
          <thead>
            <tr>
              {head.map((h) => (
                <th scope="col" key={h}>
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>{rows}</tbody>
        </table>
      </div>
    </section>
  )
}

function Result({ data }: { data: Data }) {
  const start = data.start_value
  const value = data.value ?? start
  const spy = data.spy_value ?? start
  return (
    <>
      <p className="muted">
        From {data.start} to the close on {data.end}. Week {data.weeks} of the {data.trial_weeks}-week trial.
      </p>
      <dl className="tiles">
        {[
          ['Paper portfolio', money(value), percent(value / start - 1)],
          ['Same money in SPY', money(spy), percent(spy / start - 1)],
          ['Worst fall from a peak', percent(-(data.worst_fall ?? 0)), `SPY ${percent(-(data.spy_worst_fall ?? 0))}`],
          ['Cash', money(data.cash ?? 0), ''],
        ].map(([name, main, extra]) => (
          <div className="tile" key={name}>
            <dt>{name}</dt>
            <dd>
              {main} {extra && <small>{extra}</small>}
            </dd>
          </div>
        ))}
      </dl>
      <Table
        label="Holdings"
        head={['Ticker', 'Bought', 'Value', 'Return', 'Price', 'Stop', 'Next']}
        rows={data.holdings?.map((h) => (
          <tr key={h.symbol}>
            <th scope="row">{stock(h.symbol)}</th>
            <td>{h.bought}</td>
            <td>{money(h.value)}</td>
            <td className={tone(h.return)}>{percent(h.return)}</td>
            <td>{money(h.price)}</td>
            <td>{money(h.stop)}</td>
            <td>{h.selling ? `Sell at the next close: ${h.selling}` : 'Hold'}</td>
          </tr>
        ))}
      />
      {data.trades?.length ? (
        <Table
          label="Past trades"
          head={['Ticker', 'Bought', 'Sold', 'Return', 'Why']}
          rows={data.trades.map((t) => (
            <tr key={`${t.symbol}-${t.bought}`}>
              <th scope="row">{stock(t.symbol)}</th>
              <td>{t.bought}</td>
              <td>{t.sold}</td>
              <td className={tone(t.return)}>{percent(t.return)}</td>
              <td>{t.reason}</td>
            </tr>
          ))}
        />
      ) : (
        <p className="muted">Nothing sold yet.</p>
      )}
    </>
  )
}

export function PortfolioTabs() {
  return (
    <nav className="chips admin-tabs" aria-label="Paper portfolios">
      <NavLink to="/portfolio" end>
        Momentum trial
      </NavLink>
      <NavLink to="/portfolio/mine">My trades</NavLink>
    </nav>
  )
}

export default function Portfolio() {
  const { handleApiError } = useAuth()
  const [data, setData] = useState<Data | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    getPortfolio().then(setData, (err: unknown) => {
      handleApiError(err)
      setFailed(true)
    })
  }, [handleApiError])

  return (
    <div className="page">
      <h1>Paper portfolio</h1>
      <PortfolioTabs />
      <p className="muted">
        Pretend money following the saved momentum top 10 and its exit rules. No real money and no orders. After costs;
        before taxes and dividends. Consider real money only if, after the trial, it is ahead of SPY and never fell more
        than 20% from a peak.
      </p>
      {!data ? (
        <p role="status">{failed ? 'The portfolio could not be loaded.' : 'Loading…'}</p>
      ) : !data.configured ? (
        <p className="muted">Off: no Polygon key is configured.</p>
      ) : data.status === 'incomplete' ? (
        <p role="note">Incomplete: a price or a report detail is missing, so no total is shown. Try again later.</p>
      ) : data.status === 'waiting' ? (
        <p role="status">
          {data.next_buy
            ? `Waiting for the close on ${data.next_buy.date} to buy ${data.next_buy.symbols.join(', ')}.`
            : 'Waiting for a saved momentum top 10.'}
        </p>
      ) : (
        <Result data={data} />
      )}
    </div>
  )
}
