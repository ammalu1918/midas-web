import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { addPaperEntry, deletePaperEntry, editPaperEntry, getPaper, getPaperQuote, setPaperLevel } from '../../api/client'
import type { PaperAccount, PaperEntry } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'
import { usePreference } from '../../preferences'
import { taxByYear } from '../../tax'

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

const money = (v: number | null) => (v === null ? '–' : v.toLocaleString('en-US', { style: 'currency', currency: 'USD' }))
const tone = (v: number | null) => (v === null || v === 0 ? undefined : v > 0 ? 'up' : 'down')
const shares = (v: number) => v.toLocaleString('en-US', { maximumFractionDigits: 6 })
const today = () => new Date().toLocaleDateString('en-CA', { timeZone: 'America/New_York' })
const isRate = (v: unknown): v is number => typeof v === 'number' && v >= 0 && v <= 100
const KINDS = { deposit: 'Add money', withdraw: 'Withdraw money', buy: 'Buy', sell: 'Sell' }
const blank = () => ({ kind: 'deposit' as PaperEntry['kind'], day: today(), symbol: '', quantity: '', price: '' })

type Holding = PaperAccount['holdings'][number]

/**
 * A level typed as a price, or as a percentage from the average cost. A stop is always that far
 * below and a target that far above, with or without a sign.
 */
export function levelPrice(text: string, averageCost: number, kind: 'stop' | 'target'): number | null {
  const typed = text.trim()
  if (!typed) return null
  const away = (Math.abs(Number(typed.slice(0, -1))) / 100) * (kind === 'stop' ? -1 : 1)
  const value = typed.endsWith('%') ? averageCost * (1 + away) : Number(typed.replace('$', ''))
  return Number.isFinite(value) && value > 0 ? Math.round(value * 100) / 100 : NaN
}

function Levels({ holding, busy, save }: { holding: Holding; busy: boolean; save: (stop: string, target: string) => Promise<string | null> }) {
  const [problem, setProblem] = useState<string | null>(null)
  const saved = [holding.stop && `stop ${money(holding.stop)}`, holding.target && `target ${money(holding.target)}`]
    .filter(Boolean)
    .join(', ')
  const [stop, setStop] = useState(holding.stop?.toString() ?? '')
  const [target, setTarget] = useState(holding.target?.toString() ?? '')
  return (
    <form
      className="levels"
      aria-label={`${holding.symbol} stop loss and target`}
      onSubmit={(e) => {
        e.preventDefault()
        setProblem(null)
        void save(stop, target).then(setProblem)
      }}
    >
      <input aria-label={`${holding.symbol} stop loss`} placeholder="Stop: $90 or 10%" value={stop} onChange={(e) => setStop(e.target.value)} />
      <input aria-label={`${holding.symbol} target`} placeholder="Target: $120 or 20%" value={target} onChange={(e) => setTarget(e.target.value)} />
      <button type="submit" className="secondary" disabled={busy}>
        Set
      </button>
      {/* The answer belongs beside the boxes, not at the top of the page. */}
      {problem ? (
        <small className="down" role="alert">
          Not saved. {problem}
        </small>
      ) : (
        <small className="muted">{saved ? `Saved: ${saved}` : 'None saved'}</small>
      )}
    </form>
  )
}

const ENTRIES_SHOWN = 10

const PANELS: [string, string][] = [
  ['holdings', 'Holdings'],
  ['record', 'Trade'],
  ['entries', 'Entries'],
  ['tax', 'Estimated tax'],
]

export default function MyTrades() {
  const { state, handleApiError } = useAuth()
  const email = state.status === 'signedIn' ? state.email : ''
  const [data, setData] = useState<PaperAccount | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [form, setForm] = useState(blank)
  const [editing, setEditing] = useState<number | null>(null)
  const [tab, setTab] = useState('holdings')
  const [kindFilter, setKindFilter] = useState('')
  const [tickerFilter, setTickerFilter] = useState('')
  const [allEntries, setAllEntries] = useState(false)
  const [busy, setBusy] = useState(false)
  const [shortRate, setShortRate] = usePreference(`midas.tax.short.${email}`, 24, isRate)
  const [longRate, setLongRate] = usePreference(`midas.tax.long.${email}`, 15, isRate)
  const cashKind = form.kind === 'deposit' || form.kind === 'withdraw'

  const failed = useCallback(
    (err: unknown) => {
      handleApiError(err)
      setError(err instanceof Error && err.message ? err.message : 'Something went wrong. Please try again.')
    },
    [handleApiError],
  )
  const load = useCallback(() => getPaper().then(setData, failed), [failed])
  useEffect(() => {
    void load()
  }, [load])
  useEffect(() => {
    // Each minute, so that a stop or target sale shows by itself. A missed refresh is not an error to show.
    const timer = window.setInterval(() => void getPaper().then(setData, handleApiError), 60_000)
    return () => window.clearInterval(timer)
  }, [handleApiError])

  const change = async (work: () => Promise<void>) => {
    setBusy(true)
    setError(null)
    try {
      await work()
      await load()
      return true
    } catch (err) {
      failed(err)
      return false
    } finally {
      setBusy(false)
    }
  }

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const entry = {
      kind: form.kind,
      day: form.day,
      symbol: cashKind ? null : form.symbol.trim().toUpperCase(),
      quantity: Number(form.quantity),
      price: cashKind ? 1 : Number(form.price),
    }
    if (await change(() => (editing === null ? addPaperEntry(entry) : editPaperEntry(editing, entry)))) {
      setForm({ ...blank(), kind: form.kind })
      setEditing(null)
    }
  }

  // Fills in the latest price for a trade dated today, without replacing one already typed.
  const fillPrice = () => {
    const symbol = form.symbol.trim()
    if (!symbol || form.price || form.day !== today()) return
    getPaperQuote(symbol).then(
      ({ price }) => price !== null && setForm((f) => (f.price ? f : { ...f, price: String(price) })),
      () => undefined,
    )
  }

  const edit = (entry: PaperEntry) => {
    setTab('record')
    setEditing(entry.id)
    setError(null)
    setForm({
      kind: entry.kind,
      day: entry.day,
      symbol: entry.symbol ?? '',
      quantity: String(entry.quantity),
      price: entry.symbol ? String(entry.price) : '',
    })
  }
  const cancel = () => {
    setEditing(null)
    setForm(blank())
  }
  const remove = (entry: PaperEntry) => {
    if (window.confirm(`Delete this entry of ${entry.day}?`)) void change(() => deletePaperEntry(entry.id))
  }
  // Resolves to why nothing was saved, or null.
  const saveLevels = async (holding: Holding, stopText: string, targetText: string) => {
    const average = holding.cost / holding.quantity
    const stop = levelPrice(stopText, average, 'stop')
    const target = levelPrice(targetText, average, 'target')
    if (Number.isNaN(stop) || Number.isNaN(target)) return 'Enter a price, or a percentage such as 10%.'
    setBusy(true)
    try {
      await setPaperLevel(holding.symbol, stop, target)
      await load()
      return null
    } catch (err) {
      handleApiError(err)
      return err instanceof Error && err.message ? err.message : 'Something went wrong. Please try again.'
    } finally {
      setBusy(false)
    }
  }
  const set = (field: keyof ReturnType<typeof blank>) => (e: { target: { value: string } }) =>
    setForm((f) => ({ ...f, [field]: e.target.value }))
  // Newest first; the last ten unless the list is filtered or asked for in full.
  const wanted = (data?.entries ?? [])
    .filter((e) => (!kindFilter || e.kind === kindFilter) && (!tickerFilter.trim() || (e.symbol ?? '').includes(tickerFilter.trim().toUpperCase())))
    .sort((a, b) => b.day.localeCompare(a.day) || b.id - a.id)
  const shown = allEntries ? wanted : wanted.slice(0, ENTRIES_SHOWN)
  const years = data ? taxByYear(data.sales, shortRate, longRate) : []

  return (
    <div className="page">
      <h1>Paper portfolio</h1>
      <p className="muted">Your own pretend money and trades. Nothing is bought or sold, and only you see this.</p>
      {error && <p role="alert">{error}</p>}
      {data && (
        <>
          <dl className="tiles">
            {[
              ['Portfolio value', money(data.value)],
              ['Cash', money(data.cash)],
              ['Money put in', money(data.deposited)],
              ['Same money in SPY', money(data.spy_value)],
            ].map(([name, value]) => (
              <div className="tile" key={name}>
                <dt>{name}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
        </>
      )}
      <div role="tablist" aria-label="Paper portfolio" className="tabs">
        {PANELS.map(([id, name]) => (
          <button type="button" role="tab" key={id} id={`tab-${id}`} aria-selected={tab === id} aria-controls={`panel-${id}`}
            className={tab === id ? 'tab active' : 'tab'} onClick={() => setTab(id)}>
            {name}
          </button>
        ))}
      </div>
      <div role="tabpanel" id="panel-holdings" aria-labelledby="tab-holdings" hidden={tab !== 'holdings'}>
        {!data ? !error && <p role="status">Loading…</p> : (
          <>
            {data.holdings.length === 0 ? (
              <p className="muted">No shares held. Add money, then record a buy.</p>
            ) : (
              <Table
                label="My holdings"
                head={['Ticker', 'Quantity', 'Cost', 'Price', 'Value', 'Gain or loss', 'Stop loss and target']}
                rows={data.holdings.map((h) => (
                  <tr key={h.symbol}>
                    <th scope="row">
                      <Link to={`/stocks/${encodeURIComponent(h.symbol)}`}>{h.symbol}</Link>
                    </th>
                    <td>{shares(h.quantity)}</td>
                    <td>{money(h.cost)}</td>
                    <td>{money(h.price)}</td>
                    <td>{money(h.value)}</td>
                    <td className={tone(h.gain)}>{money(h.gain)}</td>
                    <td>
                      {/* Remounted when the saved levels change, so the boxes show what is saved. */}
                      <Levels key={`${h.stop}-${h.target}`} holding={h} busy={busy} save={(s, t) => saveLevels(h, s, t)} />
                    </td>
                  </tr>
                ))}
              />
            )}
            {data.holdings.length > 0 && (
              <p className="muted">
                All your shares of a stock are sold when its price reaches the stop or the target during regular trading hours,
                recorded about 15 minutes later; this page refreshes each minute. A stock that opens past one is sold at that price, so an overnight drop can
                sell well below the stop.
                A percentage is measured from your average cost: the stop below it, the target above. Empty both boxes and press Set to
                remove them.
              </p>
            )}
          </>
        )}
      </div>
      <div role="tabpanel" id="panel-record" aria-labelledby="tab-record" hidden={tab !== 'record'}>
        <form className="card trade-form" onSubmit={(e) => void submit(e)} aria-label={editing === null ? 'New entry' : 'Edit entry'}>
          <label>
            Type
            <select value={form.kind} onChange={set('kind')}>
              {Object.entries(KINDS).map(([value, name]) => (
                <option key={value} value={value}>
                  {name}
                </option>
              ))}
            </select>
          </label>
          {!cashKind && (
            <label>
              Ticker
              <input value={form.symbol} onChange={set('symbol')} onBlur={fillPrice} required maxLength={8} />
            </label>
          )}
          <label>
            {cashKind ? 'Amount ($)' : 'Quantity'}
            <input type="number" step="any" min="0" value={form.quantity} onChange={set('quantity')} required />
          </label>
          {!cashKind && (
            <label>
              Price per share ($)
              <input type="number" step="any" min="0" value={form.price} onChange={set('price')} required />
            </label>
          )}
          <label>
            Date
            <input type="date" value={form.day} max={today()} onChange={set('day')} required />
          </label>
          <button type="submit" disabled={busy}>
            {editing === null ? 'Save' : 'Save changes'}
          </button>
          {editing !== null && (
            <button type="button" className="secondary" onClick={cancel}>
              Cancel
            </button>
          )}
        </form>
      </div>
      <div role="tabpanel" id="panel-entries" aria-labelledby="tab-entries" hidden={tab !== 'entries'}>
        {data && (
          <>
            {data.entries.length > 0 && (
              <div className="trade-form" role="search" aria-label="Filter entries">
                <label>
                  Show type
                  <select value={kindFilter} onChange={(e) => setKindFilter(e.target.value)}>
                    <option value="">All</option>
                    {Object.entries(KINDS).map(([value, name]) => (
                      <option key={value} value={value}>
                        {name}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Show ticker
                  <input value={tickerFilter} onChange={(e) => setTickerFilter(e.target.value)} maxLength={8} />
                </label>
              </div>
            )}
            {data.entries.length > 0 && wanted.length === 0 && <p className="muted">No entry matches.</p>}
            {wanted.length > 0 && (
              <Table
                label="Entries"
                head={['Date', 'Type', 'Ticker', 'Quantity or amount', 'Price', '']}
                rows={shown.map((entry) => (
                  <tr key={entry.id}>
                    <th scope="row">{entry.day}</th>
                    <td>
                      {KINDS[entry.kind]}
                      {entry.note && <small> ({entry.note})</small>}
                    </td>
                    <td>{entry.symbol ?? '–'}</td>
                    <td>{entry.symbol ? shares(entry.quantity) : money(entry.quantity)}</td>
                    <td>{entry.symbol ? money(entry.price) : '–'}</td>
                    <td>
                      <button type="button" className="link" onClick={() => edit(entry)}>
                        Edit
                      </button>
                      <button type="button" className="link" onClick={() => remove(entry)}>
                        Delete
                      </button>
                    </td>
                  </tr>
                ))}
              />
            )}
            {wanted.length > ENTRIES_SHOWN && (
              <p>
                <button type="button" className="link" onClick={() => setAllEntries(!allEntries)}>
                  {allEntries ? 'Show only the last 10' : `Show all ${wanted.length}`}
                </button>
              </p>
            )}
          </>
        )}
      </div>
      <div role="tabpanel" id="panel-tax" aria-labelledby="tab-tax" hidden={tab !== 'tax'}>
        {data && (
          <>
            <section className="card" aria-label="Estimated tax">
              <h2>Estimated tax</h2>
              <div className="trade-form">
                <label>
                  Short-term rate (%)
                  <input type="number" min="0" max="100" value={shortRate} onChange={(e) => setShortRate(Number(e.target.value))} />
                </label>
                <label>
                  Long-term rate (%)
                  <input type="number" min="0" max="100" value={longRate} onChange={(e) => setLongRate(Number(e.target.value))} />
                </label>
              </div>
              {years.length === 0 ? (
                <p className="muted">No sales yet, so no tax.</p>
              ) : (
                <table className="figures" aria-label="Tax by year">
                  <thead>
                    <tr>
                      {['Year', 'Short-term', 'Long-term', 'Estimated tax'].map((h) => (
                        <th scope="col" key={h}>
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {years.map((y) => (
                      <tr key={y.year}>
                        <th scope="row">
                          {y.year}
                          {y.washes > 0 && <small> {y.washes} possible wash sale(s)</small>}
                        </th>
                        <td className={tone(y.short)}>{money(y.short)}</td>
                        <td className={tone(y.long)}>{money(y.long)}</td>
                        <td>{money(y.tax)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              <p className="muted">
                What you might owe if these trades were real. US rules, oldest shares sold first. Wash sales are flagged, not
                adjusted, and net losses are not carried to other years or income. Not tax advice.
              </p>
            </section>
          </>
        )}
      </div>
    </div>
  )
}
