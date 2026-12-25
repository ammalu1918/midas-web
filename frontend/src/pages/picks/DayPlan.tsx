import Tabs from '../../components/Tabs'
import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { addPaperEntry, ApiError, getAutoTrades, getDayPlan, getDayPlanLog, getPaper, getPaperQuote, setPaperLevel, startAutoTrade, stopAutoTrade } from '../../api/client'
import type { AutoTrade, DayPlan as Data, PlanLogEntry } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'
import { usePreference } from '../../preferences'

type Plan = Data['plans'][number]

const money = (v: number) => v.toLocaleString('en-US', { style: 'currency', currency: 'USD' })
const percent = (v: number) => `${v > 0 ? '+' : ''}${(v * 100).toFixed(2)}%`
const tone = (v: number | null) => (v === null || v === 0 ? undefined : v > 0 ? 'up' : 'down')
const clock = (stamp: string) => stamp.slice(11, 16)
const stock = (symbol: string) => <Link to={`/stocks/${encodeURIComponent(symbol)}`}>{symbol}</Link>
const isFlag = (v: unknown): v is boolean => typeof v === 'boolean'
const today = () => new Date().toLocaleDateString('en-CA', { timeZone: 'America/New_York' })
/** The latest Eastern minute the delayed prices can show, as a plan writes its times. */
const shown = () =>
  new Date(Date.now() - 15 * 60_000).toLocaleString('sv-SE', { timeZone: 'America/New_York' }).replace(' ', 'T').slice(0, 16)
const isOn = (t: AutoTrade) => t.status === 'waiting' || t.status === 'bought'
const AUTO = {
  waiting: 'Waiting to buy',
  bought: 'Bought',
  closed: 'Done',
  missed: 'Not bought',
  refused: 'Not bought',
  cancelled: 'Turned off',
}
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

function Result({ data, trades, start }: { data: Data; trades: AutoTrade[]; start: (p: Plan) => Promise<void> }) {
  // Only a plan of today that is still running: an old one would be bought with hindsight.
  const addable = (p: Plan) => data.day === today() && p.shares > 0 && (p.status === 'open' || p.status === 'waiting')
  // Auto trade acts only on prices not yet shown, so the plan's window must still be open.
  const startable = (p: Plan) => addable(p) && p.valid_until.slice(0, 16) > shown()
  const traded = (p: Plan) => trades.find((t) => t.symbol === p.ticker && t.day === data.day && t.status !== 'cancelled')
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
              <td>
                {traded(p) ? (
                  `Auto: ${AUTO[traded(p)!.status].toLowerCase()}`
                ) : (
                  <>
                    {startable(p) && (
                      <button type="button" onClick={() => void start(p)} aria-label={`Auto trade ${p.ticker}`}>
                        Auto trade
                      </button>
                    )}{' '}
                    {addable(p) ? <AddToPortfolio plan={p} /> : '–'}
                  </>
                )}
              </td>
            </tr>
          ))}
        />
      ) : (
        <p role="status">No plan yet. The first can appear at 9:45 Eastern.</p>
      )}
      {allowed.some(addable) && (
        <p className="muted">
          “Auto trade” buys in pretend money if the price reaches the entry in time, then sells at the stop, the target or
          the time exit. “Add to portfolio” records a buy now, at the latest price, in{' '}
          <Link to="/portfolio">Paper portfolio</Link>; its stop and target sell by themselves, but nothing sells it at the
          end of the day.
        </p>
      )}
      <p className="muted">
        Limits for a {money(limits.account)} account: {money(limits.risk_per_trade)} at risk a trade, one trade a
        stock, {money(limits.daily_loss_limit)} daily loss. Whatever is left is sold at{' '}
        {allowed.length ? clock(allowed[0].time_exit) : '5 minutes before the close'}.
        {blocked > 0 && ` ${blocked} more signals were over a limit.`}
      </p>
    </>
  )
}

function Gaps({ data }: { data: Data }) {
  if (data.watchlist.length === 0) return <p className="muted">No watchlist stock has a pre-market price yet.</p>
  return (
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
  )
}

function AutoTrades({ trades, stop }: { trades: AutoTrade[]; stop: (id: number) => Promise<void> }) {
  return (
    <>
      <Table
        label="Auto trades"
        head={['Day', 'Ticker', 'Rule', 'State', 'What happened', '']}
        rows={trades.map((t) => (
          <tr key={t.id}>
            <td>{t.day}</td>
            <th scope="row">{stock(t.symbol)}</th>
            <td>{t.rule}</td>
            <td>{AUTO[t.status]}</td>
            <td>{t.note || '–'}</td>
            <td>
              {isOn(t) && (
                <button type="button" className="secondary" onClick={() => void stop(t.id)} aria-label={`Turn off ${t.symbol}`}>
                  Turn off
                </button>
              )}
            </td>
          </tr>
        ))}
      />
      <p className="muted">
        Trades are recorded about 15 minutes after they happen, at the price and time they happened. Turning one off keeps
        any shares already bought: sell them yourself.
      </p>
    </>
  )
}

function PlanLog({ day }: { day: string }) {
  const [entries, setEntries] = useState<PlanLogEntry[] | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    getDayPlanLog(day).then((r) => { setEntries(r.entries); setFailed(false) }, () => setFailed(true))
  }, [day])
  return (
    <section>
      <h2>Log of plans and outcomes for {day}</h2>
      {failed && <p role="alert">The log could not be loaded.</p>}
      {entries && entries.length === 0 && <p className="muted">Nothing logged for this day.</p>}
      {entries && entries.length > 0 && (
        <table className="ranked" aria-label="Plan log">
          <thead>
            <tr>
              {['Logged', 'Stock', 'Rule', 'Outcome', 'Return', 'Plan time', 'First bar after'].map((h) => (
                <th scope="col" key={h}>
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {entries.map((e) => (
              <tr key={`${e.logged_at}-${e.ticker}-${e.rule}`}>
                <td>{e.logged_at.slice(11, 19)}</td>
                <td>{e.ticker}</td>
                <td>{e.rule}</td>
                <td>{e.status}</td>
                <td>{e.return === null ? '–' : `${(e.return * 100).toFixed(2)}%`}</td>
                <td>{e.plan_time ? e.plan_time.slice(11, 19) : '–'}</td>
                <td>{e.first_bar_after.slice(11, 19)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="muted">Kept as seen, never changed: a plan is added once, then again each time its outcome changes. Times are UTC.</p>
    </section>
  )
}

export default function DayPlan() {
  const { handleApiError } = useAuth()
  const [stopped, setStopped] = usePreference('midas.dayplan.stop', false, isFlag)
  const [day, setDay] = useState('')
  const [asked, setAsked] = useState('')
  const [data, setData] = useState<Data | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(true)
  const [trades, setTrades] = useState<AutoTrade[]>([])
  const [refused, setRefused] = useState('')

  const fetchTrades = useCallback(
    () => getAutoTrades().then((found) => setTrades(found.trades), handleApiError),
    [handleApiError],
  )

  useEffect(() => {
    // Now and each minute, so that what the app has bought or sold shows by itself.
    void fetchTrades()
    const timer = window.setInterval(() => void fetchTrades(), 60_000)
    return () => window.clearInterval(timer)
  }, [fetchTrades])

  const change = async (act: () => Promise<void>) => {
    setRefused('')
    try {
      await act()
    } catch (err) {
      handleApiError(err)
      setRefused(err instanceof ApiError ? err.message : 'That did not work.')
    }
    await fetchTrades()
  }

  const start = (p: Plan) =>
    change(() =>
      startAutoTrade({
        ticker: p.ticker, day: data!.day, rule: p.rule, entry_low: p.entry_low, entry_high: p.entry_high, stop: p.stop,
        target: p.target, shares: p.shares, valid_from: p.valid_from, valid_until: p.valid_until, time_exit: p.time_exit,
      }),
    )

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

  useEffect(() => {
    // The server keeps the latest day ready: read it each minute. A missed read changes nothing.
    if (stopped || asked) return
    const timer = window.setInterval(
      () => void getDayPlan('').then((found) => { setData(found); setError('') }, handleApiError),
      60_000,
    )
    return () => window.clearInterval(timer)
  }, [stopped, asked, handleApiError])

  const show = (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    void fetchTrades()
    setAsked(day)
    void fetchPlans(day)
  }

  return (
    <div className="page">
      <h1>Day plan</h1>
      <Tabs
        label="Day plan"
        before={
          <>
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
                <p className="muted">The latest day is worked out each half hour, at :02 and :32, and shows by itself.</p>
                {busy && <p role="status">Working. This takes up to a minute.</p>}
                {error && <p role="alert">{error}</p>}
              </>
            )}
            {refused && <p role="alert">{refused}</p>}
          </>
        }
        tabs={[
          { id: 'plans', name: 'Plans', content: !stopped && data ? <Result data={data} trades={trades} start={start} /> : null },
          { id: 'gaps', name: 'Gaps', content: !stopped && data ? <Gaps data={data} /> : <p className="muted">No day loaded.</p> },
          {
            id: 'trades',
            name: 'Trades',
            content: trades.length > 0 ? <AutoTrades trades={trades} stop={(id) => change(() => stopAutoTrade(id))} /> : <p className="muted">No auto trades yet.</p>,
          },
          { id: 'log', name: 'Log', content: !stopped && data ? <PlanLog day={data.day} /> : <p className="muted">No day loaded.</p> },
        ]}
      />
    </div>
  )
}
