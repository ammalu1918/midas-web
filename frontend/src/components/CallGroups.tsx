import { Link } from 'react-router-dom'
import type { Excluded, NameResult } from '../api/client'
import { Badges, hasUnconfirmed, score } from './results'

const CLOSEST_HOLDS = 5

export const Stock = ({ ticker }: { ticker: string }) => <Link to={`/stocks/${encodeURIComponent(ticker)}`}>{ticker}</Link>

const money = (value: number | null | undefined) => (value == null ? '–' : value.toFixed(2))
const percent = (value: number | null | undefined) => (value == null ? '–' : `${(value * 100).toFixed(1)}%`)

type Column = [heading: string, value: (n: NameResult) => string]

const SCREEN: Column[] = [
  ['Score', (n) => score(n.score)],
  ['Screen rank', (n) => String(n.screen_rank ?? '–')],
  ['Sector', (n) => n.sector ?? '–'],
]
const STOP: Column[] = [
  ['Stop-loss', (n) => money(n.stop_loss)],
  ['Distance to stop', (n) => percent(n.stop_distance)],
]
const BUY: Column[] = [...SCREEN, ...STOP, ['Target', (n) => money(n.target)], ['Weight', (n) => percent(n.weight)]]
const HOLD: Column[] = [...SCREEN, ...STOP]

function Table({ label, names, columns }: { label: string; names: NameResult[]; columns: Column[] }) {
  return (
    <div className="table-scroll" role="group" aria-label={`${label} table`} tabIndex={0}>
      <table className="ranked" aria-label={label}>
        <thead>
          <tr>
            <th scope="col">Name</th>
            {columns.map(([heading]) => (
              <th scope="col" key={heading}>
                {heading}
              </th>
            ))}
            <th scope="col">Reason</th>
          </tr>
        </thead>
        <tbody>
          {names.map((n) => (
            <tr key={n.ticker}>
              <th scope="row">
                <Stock ticker={n.ticker} />
              </th>
              {columns.map(([heading, value]) => (
                <td key={heading}>{value(n)}</td>
              ))}
              <td className="reason">
                {(n.status === 'skipped' ? n.skip_reason : n.reason) ?? ''}
                <div>
                  <Badges
                    skipped={n.status === 'skipped'}
                    news={n.data.news.status}
                    unconfirmed={hasUnconfirmed(n)}
                    lowEvidence={n.low_evidence}
                  />
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Group({ title, names, columns, note }: { title: string; names: NameResult[]; columns: Column[]; note?: string }) {
  return (
    <>
      <h3>{title}</h3>
      {note && <p className="muted">{note}</p>}
      {names.length > 0 ? <Table label={title} names={names} columns={columns} /> : <p className="muted">None.</p>}
    </>
  )
}

/** Names grouped by the call made on them, in the order given. A weekly report always says what its
 * Buys are, if only that there are none. */
export default function CallGroups({ names, weekly }: { names: NameResult[]; weekly: boolean }) {
  const called = (action: NameResult['action']) => names.filter((n) => n.status === 'researched' && n.action === action)
  const buys = called('Buy')
  const holds = called('Hold')
  const sells = called('Sell')
  const uncalled = names.filter((n) => n.status === 'skipped' || n.action === null)
  const noBuy = weekly && buys.length === 0
  const cash = Math.max(0, 1 - buys.reduce((sum, n) => sum + (n.weight ?? 0), 0))

  return (
    <>
      {(weekly || buys.length > 0) && (
        <>
          <h3>Buy</h3>
          {buys.length > 0 ? <Table label="Buy" names={buys} columns={BUY} /> : <p>No Buy candidates this week.</p>}
          {weekly && <p className="muted">Cash: {percent(cash)}</p>}
        </>
      )}
      {noBuy && holds.length > 0 ? (
        <>
          <Group
            title="Closest Holds"
            note="The highest-scoring Holds. None of them is a Buy."
            names={holds.slice(0, CLOSEST_HOLDS)}
            columns={HOLD}
          />
          {holds.length > CLOSEST_HOLDS && <Group title="Other Holds" names={holds.slice(CLOSEST_HOLDS)} columns={HOLD} />}
        </>
      ) : (
        (weekly || holds.length > 0) && <Group title="Hold" names={holds} columns={HOLD} />
      )}
      {(weekly || sells.length > 0) && <Group title="Sell" names={sells} columns={SCREEN} />}
      {uncalled.length > 0 && <Group title="No call" names={uncalled} columns={SCREEN} />}
      {names.some((n) => n.stop_loss != null) && (
        <p className="muted">Stop-loss and target are volatility-based guides, not forecasts or advice.</p>
      )}
    </>
  )
}

export function PassedOver({ excluded }: { excluded: Excluded[] }) {
  if (excluded.length === 0) return null
  return (
    <>
      <h3>Not researched: sector cap</h3>
      <p className="muted">The screen ranked these highly, but their sector already had its places.</p>
      <ul>
        {excluded.map((e) => (
          <li key={e.ticker}>
            {e.ticker} ({e.sector}, screen rank {e.screen_rank})
          </li>
        ))}
      </ul>
    </>
  )
}
