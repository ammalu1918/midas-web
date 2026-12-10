import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { addPaperEntry, ApiError, getDayPlan, getPaper, getPaperQuote, setPaperLevel } from '../api/client'
import type { DayPlan as Data } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { usePreference } from '../preferences'

type Plan = Data['plans'][number]

const money = (v: number) => v.toLocaleString('en-US', { style: 'currency', currency: 'USD' })
const percent = (v: number) => `${v > 0 ? '+' : ''}${(v * 100).toFixed(2)}%`
const tone = (v: number | null) => (v === null || v === 0 ? undefined : v > 0 ? 'up' : 'down')
const clock = (stamp: string) => stamp.slice(11, 16)
const stock = (symbol: string) => <Link to={`/stocks/${encodeURIComponent(symbol)}`}>{symbol}</Link>
const isFlag = (v: unknown): v is boolean => typeof v === 'boolean'
const today = () => new Date().toLocaleDateString('en-CA', { timeZone: 'America/New_York' })
const STATUS = {
  waiting: 'Waiting for a fill',
  'not filled': 'Not filled',
  open: 'Open',
  stop: 'Hit the stop',
  target: 'Hit the target',
  time: 'Sold at the time exit',
}

function Table({ label, head, rows }: { label: string; head: string[]; rows: React.ReactNode }) {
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

function status(p: Plan) {
  const passed = p.status === 'open' && (p.last < p.entry_low || p.last > p.entry_high)
  return (
    <>
      {STATUS[p.status]}
      {p.return !== null && <span className={tone(p.return)}> {percent(p.return)}</span>}
      {passed && <small> Now {money(p.last)}, outside the entry</small>}
    </>
  )
}

/** Records the plan as a pretend buy in My trades, at the latest price. */
function AddToPortfolio({ plan }: { plan: Plan }) {
  const { handleApiError } = useAuth()
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState('')
  const [problem, setProblem] = useState('')

  const add = async () => {
    setBusy(true)
    setProblem('')
    try {
      const { price } = await getPaperQuote(plan.ticker)
      if (price === null) return setProblem('No price could be had. Try again.')
      if (price <= plan.stop || price >= plan.target)
        return setProblem(`Not added: the price, ${money(price)}, is past the stop or target.`)
      // A stop and target cover a whole holding, so one already held keeps its own.
      const held = (await getPaper()).holdings.some((h) => h.symbol === plan.ticker)
      await addPaperEntry({ kind: 'buy', day: today(), symbol: plan.ticker, quantity: plan.shares, price })
      const bought = `Bought ${plan.shares} at ${money(price)}.`
      if (held) return setDone(`${bought} Stop and target left as they were.`)
      try {
        await setPaperLevel(plan.ticker, plan.stop, plan.target)
        setDone(`${bought} Stop and target saved.`)
      } catch (err) {
        handleApiError(err)
        setDone(`${bought} Stop and target not saved.`)
      }
    } catch (err) {
      handleApiError(err)
      setProblem(err instanceof ApiError ? `Not added. ${err.message}` : 'Not added.')
    } finally {
      setBusy(false)
    }
  }

  if (done) return <small role="status">{done}</small>
  return (
    <>
      <button type="button" className="secondary" onClick={() => void add()} disabled={busy} aria-label={`Add ${plan.ticker} to portfolio`}>
        Add to portfolio
      </button>
      {problem && <small role="alert">{problem}</small>}
    </>
  )
}

function Result({ data }: { data: Data }) {
  // Only a plan of today that is still running: an old one would be bought with hindsight.
  const addable = (p: Plan) => data.day === today() && p.shares > 0 && (p.status === 'open' || p.status === 'waiting')
  const { limits } = data
  const allowed = data.plans.filter((p) => !p.blocked)
  const blocked = data.plans.length - allowed.length
  return (
    <>
      <p className="muted">
        {data.day}, {data.names} most traded S&P 500 stocks.{' '}
        {data.as_of ? `Prices up to ${clock(data.as_of)} Eastern.` : 'The market has not opened yet.'}
        {data.missing > 0 && ` ${data.missing} could not be fetched.`}
      </p>
      {data.watchlist.length > 0 && (
        <Table
          label="Pre-market gaps"
          head={['Ticker', 'Pre-market price', 'Gap from last close']}
          rows={data.watchlist.map((w) => (
            <tr key={w.ticker}>
              <th scope="row">{stock(w.ticker)}</th>
              <td>{money(w.price)}</td>
              <td className={tone(w.gap)}>{percent(w.gap)}</td>
            </tr>
          ))}
        />
      )}
      {allowed.length ? (
        <Table
          label="Plans"
          head={['From', 'Ticker', 'Rule', 'Buy between', 'Stop', 'Target', 'Shares', 'Valid until', 'What happened', 'Portfolio']}
          rows={allowed.map((p) => (
            <tr key={`${p.ticker}-${p.rule}`}>
              <td>{clock(p.valid_from)}</td>
              <th scope="row">{stock(p.ticker)}</th>
              <td>{p.rule}</td>
              <td>
                {money(p.entry_low)} – {money(p.entry_high)}
              </td>
              <td>{money(p.stop)}</td>
              <td>{money(p.target)}</td>
              <td>{p.shares}</td>
              <td>{clock(p.valid_until)}</td>
              <td>{status(p)}</td>
              <td>{addable(p) ? <AddToPortfolio plan={p} /> : '–'}</td>
            </tr>
          ))}
        />
      ) : (
        <p role="status">No plan yet. The first can appear at 9:45 Eastern.</p>
      )}
      {allowed.some(addable) && (
        <p className="muted">
          “Add to portfolio” records a pretend buy at the latest price in <Link to="/portfolio">Paper portfolio</Link>. The
          stop and target there act on daily closes only, and nothing is sold at the end of the day: sell it yourself.
        </p>
      )}
      <p className="muted">
        Limits for a {money(limits.account)} account: {money(limits.risk_per_trade)} at risk a trade, {limits.max_trades}{' '}
        trades a day, one per stock, {money(limits.daily_loss_limit)} daily loss. Whatever is left is sold at{' '}
        {allowed.length ? clock(allowed[0].time_exit) : '5 minutes before the close'}.
        {blocked > 0 && ` ${blocked} more signals were over a limit.`}
      </p>
    </>
  )
}

export default function DayPlan() {
  const { handleApiError } = useAuth()
  const [stopped, setStopped] = usePreference('midas.dayplan.stop', false, isFlag)
  const [day, setDay] = useState('')
  const [data, setData] = useState<Data | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(true)

  const fetchPlans = useCallback(
    (wanted: string) =>
      getDayPlan(wanted)
        .then(
          (found) => {
            setData(found)
            setError('')
          },
          (err: unknown) => {
            handleApiError(err)
            setData(null)
            setError(err instanceof ApiError ? err.message : 'The plans could not be loaded.')
          },
        )
        .finally(() => setBusy(false)),
    [handleApiError],
  )

  useEffect(() => {
    // The latest day, on opening the page and when plans are switched back on.
    if (!stopped) void fetchPlans('')
  }, [stopped, fetchPlans])

  const show = (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    void fetchPlans(day)
  }

  return (
    <div className="page">
      <h1>Day plan</h1>
      <p role="note" className="card">
        <strong>Not validated. Do not trade these with real money.</strong> All four rules lost money after costs when
        tested, and prices here are about 15 minutes late, so an entry has often gone by the time you see it.
      </p>
      <label>
        <input type="checkbox" checked={stopped} onChange={(e) => setStopped(e.target.checked)} /> Stop new plans
      </label>
      {stopped ? (
        <p role="status">Stopped: no plans are made or shown.</p>
      ) : (
        <>
          <form onSubmit={show}>
            <label>
              Day (empty for the latest) <input type="date" value={day} onChange={(e) => setDay(e.target.value)} />
            </label>{' '}
            <button type="submit" disabled={busy}>
              Refresh
            </button>
          </form>
          {busy && <p role="status">Working. This takes up to a minute.</p>}
          {error && <p role="alert">{error}</p>}
          {data && <Result data={data} />}
        </>
      )}
    </div>
  )
}
