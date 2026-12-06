import { Link } from 'react-router-dom'
import type { Excluded, Mode, NameResult } from '../api/client'
import { Badges, hasUnconfirmed, rules, score } from './results'

const CLOSEST_HOLDS = 5

export const Stock = ({ ticker }: { ticker: string }) => <Link to={`/stocks/${encodeURIComponent(ticker)}`}>{ticker}</Link>

const money = (value: number | null | undefined) => (value == null ? '–' : value.toFixed(2))
const percent = (value: number | null | undefined) => (value == null ? '–' : `${(value * 100).toFixed(1)}%`)

type Column = [heading: string, value: (n: NameResult) => string]

const SCREEN: Column[] = [
  ['Score', (n) => score(n.score)],
  ['Screen rank', (n) => String(n.screen_rank ?? '–')],
  ['Sector', (n) => n.sector ?? '–'],
  ['Last close', (n) => (n.price == null ? '–' : `${money(n.price)}${n.price_date ? ` (${n.price_date})` : ''}`)],
]
const STOP: Column[] = [
  ['Stop-loss', (n) => money(n.stop_loss)],
  ['Distance to stop', (n) => percent(n.stop_distance)],
]
const WEIGHT: Column = ['Weight', (n) => percent(n.weight)]
/** A rule-based strategy ranks by its own score. */
const rankedBy = (mode: Mode) =>
  SCREEN.map(([heading, value]): Column => [heading === 'Screen rank' ? (rules(mode)?.rank ?? heading) : heading, value])
const MOMENTUM = rankedBy('momentum')
const LONG_TERM = rankedBy('long_term_value')
const COLUMNS: Record<Mode, { buy: Column[]; hold: Column[]; rest: Column[] }> = {
  balanced: { buy: [...SCREEN, ...STOP, ['Target', (n) => money(n.target)], WEIGHT], hold: [...SCREEN, ...STOP], rest: SCREEN },
  // Neither sets a target.
  momentum: { buy: [...MOMENTUM, ...STOP, WEIGHT], hold: [...MOMENTUM, ...STOP], rest: MOMENTUM },
  long_term_value: { buy: [...LONG_TERM, ...STOP, WEIGHT], hold: [...LONG_TERM, ...STOP], rest: LONG_TERM },
}

type TableProps = { label: string; names: NameResult[]; columns: Column[]; mode: Mode }

function Table({ label, names, columns, mode }: TableProps) {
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
                    news={rules(mode) ? undefined : n.data.news.status}
                    newsReason={n.data.news.reason}
                    unstable={n.unstable}
                    nearThreshold={n.near_threshold}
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

function Group({ title, names, columns, mode, note }: Omit<TableProps, 'label'> & { title: string; note?: string }) {
  return (
    <>
      <h3>{title}</h3>
      {note && <p className="muted">{note}</p>}
      {names.length > 0 ? <Table label={title} names={names} columns={columns} mode={mode} /> : <p className="muted">None.</p>}
    </>
  )
}

/** Names grouped by the call made on them, in the order given. A weekly report always says what its
 * Buys are, if only that there are none. */
export default function CallGroups({ names, weekly, mode }: { names: NameResult[]; weekly: boolean; mode: Mode }) {
  const columns = COLUMNS[mode]
  const called = (action: NameResult['action']) => names.filter((n) => n.status === 'researched' && n.action === action)
  const buys = called('Buy')
  const holds = called('Hold')
  const sells = called('Sell')
  const uncalled = names.filter((n) => n.status === 'skipped' || n.action === null)
  const noBuy = weekly && buys.length === 0
  // A weekly report says when it has no Holds or Sells. Momentum lists only Buys, so there the
  // empty groups would suggest that nothing failed.
  const listsAll = weekly && mode !== 'momentum'
  const cash = Math.max(0, 1 - buys.reduce((sum, n) => sum + (n.weight ?? 0), 0))

  return (
    <>
      {(weekly || buys.length > 0) && (
        <>
          <h3>Buy</h3>
          {buys.length > 0 ? (
            <Table label="Buy" names={buys} columns={columns.buy} mode={mode} />
          ) : (
            <p>No Buy candidates this week.</p>
          )}
          {weekly && <p className="muted">Cash: {percent(cash)}</p>}
        </>
      )}
      {noBuy && holds.length > 0 ? (
        <>
          <Group
            title="Closest Holds"
            note="The highest-scoring Holds. None of them is a Buy."
            names={holds.slice(0, CLOSEST_HOLDS)}
            columns={columns.hold}
            mode={mode}
          />
          {holds.length > CLOSEST_HOLDS && (
            <Group title="Other Holds" names={holds.slice(CLOSEST_HOLDS)} columns={columns.hold} mode={mode} />
          )}
        </>
      ) : (
        (listsAll || holds.length > 0) && <Group title="Hold" names={holds} columns={columns.hold} mode={mode} />
      )}
      {(listsAll || sells.length > 0) && <Group title="Sell" names={sells} columns={columns.rest} mode={mode} />}
      {uncalled.length > 0 && <Group title="No call" names={uncalled} columns={columns.rest} mode={mode} />}
      {names.some((n) => n.stop_loss != null) && (
        <p className="muted">
          {rules(mode) ? 'The stop is a volatility-based guide' : 'Stop-loss and target are volatility-based guides'}, not
          forecasts or advice.
        </p>
      )}
    </>
  )
}

/** What to do with each Buy of a rule-based strategy, as the agent states it. Nothing here watches it. */
export function Plans({ names }: { names: NameResult[] }) {
  const planned = names.flatMap((n) => (n.plan ? [{ ticker: n.ticker, plan: n.plan }] : []))
  if (planned.length === 0) return null
  return (
    <>
      <h3>Buy plans (plan, not a forecast)</h3>
      <div className="table-scroll" role="group" aria-label="Buy plans table" tabIndex={0}>
        <table className="ranked" aria-label="Buy plans">
          <thead>
            <tr>
              <th scope="col">Name</th>
              <th scope="col">Planned buy date</th>
              <th scope="col">Review date</th>
              <th scope="col">Leave when</th>
            </tr>
          </thead>
          <tbody>
            {planned.map(({ ticker, plan }) => (
              <tr key={ticker}>
                <th scope="row">{ticker}</th>
                <td>{plan.buy_date}</td>
                <td>{plan.review_date}</td>
                <td className="reason">{plan.exit_reasons.join('; ')}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted">
        A name missing from a later report is not by itself a reason to sell. Nothing here watches these positions:
        checking the exits is up to you.
      </p>
    </>
  )
}

export function Unsupported({ tickers }: { tickers: string[] }) {
  if (tickers.length === 0) return null
  return (
    <>
      <h3>Not ranked: unsupported</h3>
      <p className="muted">REITs are judged on funds from operations, which Midas does not have.</p>
      <p>{tickers.join(', ')}</p>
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
