import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, getOutlook } from '../../api/client'
import type { Outlook } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'

const money = (v: number | null) => (v === null ? '–' : v.toLocaleString('en-US', { style: 'currency', currency: 'USD' }))
const signed = (v: number | null, unit = '%') => (v === null ? '–' : `${v > 0 ? '+' : ''}${v.toFixed(2)}${unit}`)
const tone = (v: number | null) => (v === null || v === 0 ? undefined : v > 0 ? 'up' : 'down')
const stock = (symbol: string) => <Link to={`/stocks/${encodeURIComponent(symbol)}`}>{symbol}</Link>

function Table({ label, head, rows }: { label: string; head: string[]; rows: ReactNode }) {
  return (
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
  )
}

function Rates({ market }: { market: NonNullable<Outlook['market']> }) {
  const { yields, inflation, dollar } = market
  return (
    <section className="card">
      <h2>Rates, prices and the dollar</h2>
      <ul>
        {yields?.rates.map((r) => (
          <li key={r.name}>
            {r.name}: {r.value.toFixed(2)}% ({signed(r.change, ' points')} on the week)
          </li>
        ))}
        {inflation && (
          <li>
            Consumer prices, {inflation.month.slice(0, 7)}: {inflation.all.toFixed(1)}% over a year ({inflation.core.toFixed(1)}%
            without food and energy)
          </li>
        )}
        <li>
          Dollar fund (UUP): <span className={tone(dollar)}>{signed(dollar)}</span> on the week
        </li>
      </ul>
      {(!yields || !inflation) && <p className="muted">Some of these could not be had just now.</p>}
    </section>
  )
}

function Breadth({ market }: { market: NonNullable<Outlook['market']> }) {
  const { breadth, sectors, spy } = market
  return (
    <section className="card">
      <h2>Breadth and sectors</h2>
      <p>
        S&P 500 fund (SPY): <span className={tone(spy)}>{signed(spy)}</span> on the week.{' '}
        {breadth
          ? `${breadth.up} liquid stocks rose and ${breadth.down} fell (${Math.round((breadth.up / (breadth.up + breadth.down)) * 100)}% rose).`
          : 'The count of rising and falling stocks could not be had.'}
      </p>
      {sectors.length > 0 && (
        <Table
          label="Sectors"
          head={['Sector', 'Fund', 'Week']}
          rows={sectors.map((s) => (
            <tr key={s.symbol}>
              <th scope="row">{s.name}</th>
              <td>{s.symbol}</td>
              <td className={tone(s.change)}>{signed(s.change)}</td>
            </tr>
          ))}
        />
      )}
    </section>
  )
}

function Positions({ holdings }: { holdings: Outlook['holdings'] }) {
  const risk = holdings.reduce((sum, h) => sum + (h.at_risk ?? 0), 0)
  const bare = holdings.filter((h) => h.stop === null)
  const unprotected = bare.reduce((sum, h) => sum + (h.value ?? 0), 0)
  return (
    <section className="card">
      <h2>Your levels and loss limits</h2>
      {holdings.length === 0 ? (
        <p className="muted">No shares held.</p>
      ) : (
        <>
          <Table
            label="Levels"
            head={['Ticker', 'Price', 'Stop', 'Target', 'Lost if stopped']}
            rows={holdings.map((h) => (
              <tr key={h.symbol}>
                <th scope="row">{stock(h.symbol)}</th>
                <td>{money(h.price)}</td>
                <td>{h.stop === null ? <strong className="down">No stop</strong> : money(h.stop)}</td>
                <td>{money(h.target)}</td>
                <td>{money(h.at_risk)}</td>
              </tr>
            ))}
          />
          <p>
            Lost if every stop is hit at its level: {money(risk)}.
            {bare.length > 0 && ` ${money(unprotected)} is held with no stop.`} A price that jumps past a stop loses more.
          </p>
          <p className="muted">
            Set or change them on <Link to="/portfolio">Paper portfolio</Link>.
          </p>
          {holdings.some((h) => h.headlines.length > 0) && <h3>Headlines</h3>}
          <ul>
            {holdings.flatMap((h) =>
              h.headlines.map((n) => (
                <li key={`${h.symbol}-${n.url}`}>
                  {h.symbol}, {n.day}:{' '}
                  <a href={n.url} target="_blank" rel="noreferrer">
                    {n.title}
                  </a>
                </li>
              )),
            )}
          </ul>
        </>
      )}
    </section>
  )
}

export default function WeekAhead() {
  const { handleApiError } = useAuth()
  const [data, setData] = useState<Outlook | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    getOutlook().then(setData, (err: unknown) => {
      handleApiError(err)
      setError(err instanceof ApiError ? err.message : 'The week ahead could not be loaded.')
    })
  }, [handleApiError])

  return (
    <div className="page">
      <h1>Week ahead</h1>
      <p className="muted">What moved last week and what is coming. These are facts to read, not a forecast.</p>
      {error && <p role="alert">{error}</p>}
      {!data ? (
        !error && <p role="status">Working. This takes up to a minute.</p>
      ) : (
        <>
          <section className="card">
            <h2>Calendar</h2>
            {data.events.length === 0 ? (
              <p className="muted">No Fed decision or CPI release in the next 45 days on the saved list.</p>
            ) : (
              <ul>
                {data.events.map((e) => (
                  <li key={`${e.day}-${e.name}`}>
                    {e.day}: {e.name}
                  </li>
                ))}
              </ul>
            )}
            {data.events_short && <p role="alert">The saved list of dates is running out and needs updating.</p>}
            <p className="muted">Earnings dates are not included: check them for your stocks yourself.</p>
          </section>
          {data.market ? (
            <>
              <p className="muted">Market figures to the close of {data.market.week_to ?? '–'}.</p>
              <Rates market={data.market} />
              <Breadth market={data.market} />
              <Positions holdings={data.holdings} />
            </>
          ) : (
            <p role="status">No price source is set up, so there are no market figures.</p>
          )}
          <section className="card">
            <h2>Momentum picks</h2>
            {data.picks ? (
              <>
                <p>
                  From the report of {data.picks.as_of}:{' '}
                  {data.picks.symbols.length === 0
                    ? 'no Buy.'
                    : data.picks.symbols.map((s, i) => (
                        <span key={s}>
                          {i > 0 && ', '}
                          {stock(s)}
                        </span>
                      ))}
                </p>
                <p className="muted">
                  Momentum passed its backtest by a small margin: these are rules, not forecasts. See{' '}
                  <Link to="/plan">My plan</Link>.
                </p>
              </>
            ) : (
              <p className="muted">
                No momentum report yet. Run one on <Link to="/weekly">Weekly top 10</Link>.
              </p>
            )}
          </section>
        </>
      )}
    </div>
  )
}
