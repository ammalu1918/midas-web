import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ApiError, getMomentumWeek, getMonthlyOutlook, getPrediction, getReview, getScenarios, writeScenarios } from '../../api/client'
import type { MonthlyOutlook, MonthlyOutlooks, Prediction, Review as ReviewData, ReviewCard, StoredScenario, TrackRecord } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'
import { MIN_WEEKS, scorecard } from '../../scorecard'
import Weekly from './Weekly'

const money = (v: number | null) => (v === null ? '–' : v.toLocaleString('en-US', { style: 'currency', currency: 'USD' }))
const pct = (v: number | null, signed = true) => (v === null ? '–' : `${signed && v > 0 ? '+' : ''}${(v * 100).toFixed(2)}%`)
const stock = (symbol: string) => <Link to={`/stocks/${encodeURIComponent(symbol)}`}>{symbol}</Link>
function Fold({ title, open = false, children }: { title: string; open?: boolean; children: React.ReactNode }) {
  return (
    <details className="fold" open={open}>
      <summary>{title}</summary>
      {children}
    </details>
  )
}

const list = (items: string[], empty: string) => (items.length === 0 ? <p className="muted">{empty}</p> : <ul>{items.map((i) => <li key={i}>{i}</li>)}</ul>)

function Changes({ data }: { data: ReviewData }) {
  const c = data.changes
  if (!c) return null
  const none = !c.added.length && !c.dropped.length && !c.labels.length && !c.scores.length && !c.flags.length
  return (
    <Fold title={none ? 'What changed since last week: nothing' : 'What changed since last week'} open={!none}>
    <section className="card" aria-label="What changed">
      {c.previous === null ? (
        <p className="muted">There is no earlier momentum report to compare with.</p>
      ) : (
        <>
          <p className="muted">Compared with the report of {c.previous}.</p>
          {none && <p>Nothing changed.</p>}
          <ul>
            {c.added.map((a) => (
              <li key={`a${a.symbol}`}>{stock(a.symbol)} is new on the Buy list{a.was ? ` (was ${a.was})` : ''}.</li>
            ))}
            {c.dropped.map((d) => (
              <li key={`d${d.symbol}`}>
                {stock(d.symbol)} left the Buy list: {d.now ?? 'off the list'}{d.reason ? `, ${d.reason}` : ''}.
              </li>
            ))}
            {c.labels.map((l) => (
              <li key={`l${l.symbol}`}>
                {stock(l.symbol)} went from {l.was ?? 'unlisted'} to {l.now ?? 'unlisted'}.
              </li>
            ))}
            {c.scores.map((s) => (
              <li key={`s${s.symbol}`}>
                {stock(s.symbol)}: score {s.was.toFixed(2)} to {s.now.toFixed(2)}.
              </li>
            ))}
            {c.flags.map((f) => (
              <li key={`f${f.symbol}`}>
                {stock(f.symbol)} has a new flag: {f.flags.join(', ')}.
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
    </Fold>
  )
}

function Alerts({ data }: { data: ReviewData }) {
  return (
    <section className={data.alerts.length > 0 ? 'card alerts-warn' : 'card'} aria-label="Alerts">
      <h2>Needs a look</h2>
      {data.alerts.length === 0 ? (
        <p className="muted">Nothing: no stop reached, no review date, no broken thesis, no data gap.</p>
      ) : (
        <ul>
          {data.alerts.map((a) => (
            <li key={a.text}>
              <strong>{a.kind}</strong>: {a.text}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

function RangeBar({ o }: { o: MonthlyOutlook }) {
  const { p5, p16, p84, p95 } = o.band
  const low = Math.min(p5, o.base.worst_month, 0)
  const high = Math.max(p95, 0)
  const at = (v: number) => `${(((v - low) / (high - low)) * 100).toFixed(1)}%`
  const text = `One-month range: 68% of past months fell between ${pct(p16)} and ${pct(p84)}; 90% between ${pct(p5)} and ${pct(p95)}.`
  return (
    <div role="img" aria-label={text} style={{ position: 'relative', height: 14, background: 'var(--border, #ddd)', borderRadius: 7, margin: '0.5rem 0' }}>
      <div style={{ position: 'absolute', top: 0, bottom: 0, left: at(p5), width: `calc(${at(p95)} - ${at(p5)})`, background: '#9db8d9', borderRadius: 7 }} />
      <div style={{ position: 'absolute', top: 0, bottom: 0, left: at(p16), width: `calc(${at(p84)} - ${at(p16)})`, background: '#3b6ea8', borderRadius: 7 }} />
      <div title="no change" style={{ position: 'absolute', top: -3, bottom: -3, left: at(0), width: 2, background: '#222' }} />
    </div>
  )
}

function OutlookBlock({ o }: { o: MonthlyOutlook | undefined }) {
  if (!o) return <p className="muted">No monthly outlook: too little price history.</p>
  const b = o.base
  return (
    <>
      <h4>Monthly outlook ({o.label.replace(/\.$/, '').toLowerCase()})</h4>
      <RangeBar o={o} />
      <p>
        The range of ordinary months, from {o.method === 'empirical' ? 'this name’s own past 21-day returns' : 'its volatility, scaled'}: 68% of
        months {pct(o.band.p16)} to {pct(o.band.p84)}, 90% {pct(o.band.p5)} to {pct(o.band.p95)}. Dark band 68%, light band 90%, line at no change.
      </p>
      <p>
        Base rates over {b.months} months ({b.from} to {b.to}): up in {pct(b.up, false)}, average {pct(b.mean)}, median {pct(b.median)}, typical
        drawdown {pct(b.typical_drawdown)}, worst drawdown {pct(b.worst_drawdown)}, worst month {pct(b.worst_month)}.
      </p>
      {o.flags.length > 0 && <p>Flags: {o.flags.join(', ')}.</p>}
    </>
  )
}

function ScenarioBlock({ symbol, found, onWritten }: { symbol: string; found: StoredScenario | undefined; onWritten: (s: StoredScenario) => void }) {
  const { handleApiError } = useAuth()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const write = async () => {
    setBusy(true)
    setError('')
    try {
      onWritten(await writeScenarios(symbol))
    } catch (err) {
      handleApiError(err)
      setError(err instanceof ApiError ? err.message : 'The scenarios could not be written.')
    } finally {
      setBusy(false)
    }
  }
  const shown = found?.body
  const text = new Map([...(shown?.inputs.evidence ?? []), ...(shown?.inputs.catalysts ?? [])].map((e) => [e.id, e.text]))
  return (
    <>
      <h4>Scenarios (outlook, not a forecast)</h4>
      {shown && found ? (
        <>
          <p className="muted">
            Written for {found.as_of} by the agent from the figures above and the evidence below. Every number and evidence id was
            checked against what it was given; {shown.passed ?? '?'} of {shown.runs ?? '?'} runs passed.
          </p>
          {found.unstable && <p role="note">Unstable: the repeated runs relied on different evidence, so read these with care.</p>}
          {(['bull', 'base', 'bear'] as const).map((k) => {
            const c = shown.scenarios[k]
            return (
              <div key={k}>
                <p>
                  <strong>{k[0].toUpperCase() + k.slice(1)}:</strong> {c.driver} <span className="muted">({c.evidence.join(', ') || 'no evidence'})</span>
                </p>
                <ul>
                  {c.catalysts.map((x) => (
                    <li key={`c${x}`}>Catalyst: {x}</li>
                  ))}
                  {c.confirms.map((x) => (
                    <li key={`o${x}`}>Playing out if: {x}</li>
                  ))}
                  {c.invalidates.map((x) => (
                    <li key={`i${x}`}>Invalidated by: {x}</li>
                  ))}
                </ul>
              </div>
            )
          })}
          {(shown.scenarios.assumptions?.length ?? 0) > 0 && <p>Assumptions: {shown.scenarios.assumptions?.join('; ')}.</p>}
          {(shown.scenarios.data_gaps?.length ?? 0) > 0 && <p>Gaps: {shown.scenarios.data_gaps?.join('; ')}.</p>}
          <details>
            <summary>Evidence the scenarios cite</summary>
            <ul>
              {[...text].map(([id, t]) => (
                <li key={id}>
                  {id}: {t}
                </li>
              ))}
            </ul>
          </details>
        </>
      ) : (
        <p className="muted">No scenarios written yet.</p>
      )}
      <button type="button" onClick={write} disabled={busy}>
        {busy ? 'Writing, about a minute…' : found ? 'Write again tomorrow' : 'Write scenarios'}
      </button>
      {!found && <span className="muted"> Uses the AI model: three runs, a few cents.</span>}
      {error && <p role="alert">{error}</p>}
    </>
  )
}

function PredictionCard({ data, missing }: { data: Prediction | null; missing: boolean }) {
  if (missing) {
    return (
      <section className="card" aria-label="Next-month prediction">
        <h2>Next-month prediction (not validated)</h2>
        <p className="muted">No prediction list has been made yet. The weekend job makes one after Friday&apos;s close, and it takes about ten minutes.</p>
      </section>
    )
  }
  if (!data) return null
  const t = data.study
  return (
    <section className="card" aria-label="Next-month prediction">
      <h2>Next-month prediction (not validated)</h2>
      <p role="note">
        <strong>{data.label}</strong>
        {t.result ? ` In its test over ${t.cohorts ?? '?'} months it ${t.result}: the lead over SPY had a t-statistic of ${t.t_28_days ?? '?'} (sell after 28 days) and ${t.t_timing_rules ?? '?'} (sell by the rules below), where ${t.needed_t ?? '?'} was needed. Treat it as an experiment, not a pick.` : ''}
      </p>
      <p className="muted">List made from the close of {data.as_of}. It gives no probability figure and no forecast price.</p>
      <div className="table-scroll" role="group" aria-label="Prediction table" tabIndex={0}>
        <table className="ranked" aria-label="Prediction list">
          <thead>
            <tr>
              {['#', 'Stock', 'Buy point', 'Sell point (take profit)', 'Stop: sell at or below', 'Stop distance'].map((h) => (
                <th scope="col" key={h}>
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.picks.map((p) => (
              <tr key={p.ticker}>
                <th scope="row">{p.rank}</th>
                <td>{stock(p.ticker)}</td>
                <td>{money(p.buy_at)}</td>
                <td>{money(p.sell_at)}</td>
                <td>{money(p.stop_at)}</td>
                <td>{pct(p.stop_pct, false)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <h3>When to buy and when to sell</h3>
      <ul>
        <li>Buy point: today&apos;s price, bought in the first session after the signal Friday. Skip it if the stock has opened well above that.</li>
        <li>Sell point: the top of the stock&apos;s own typical month (84th percentile of its past 21-session returns) applied to today&apos;s price. It is a level to take profit, not a forecast, and the rule is untested.</li>
        {data.rules.buy && <li>Buy: {data.rules.buy}.</li>}
        {data.rules.stop && <li>Stop: {data.rules.stop}. The level above uses today&apos;s price; recompute it from your own buy price.</li>}
        {data.rules.rank && <li>List: {data.rules.rank}.</li>}
        {data.rules.time && <li>Time: {data.rules.time}.</li>}
      </ul>
    </section>
  )
}

function Calibration({ data }: { data: MonthlyOutlooks | null }) {
  const c = data?.calibration
  if (!c) return null
  return (
    <section className="card" aria-label="How the ranges held up">
      <h2>How the monthly ranges held up</h2>
      {c.months === 0 ? (
        <p className="muted">No stated range has had its month yet. Each range is saved when this page is first opened and scored 21 sessions later.</p>
      ) : (
        <p>
          {c.months} scored months: {pct(c.share68, false)} landed inside the 68% range (expected 68%) and {pct(c.share90, false)} inside the 90% range
          (expected 90%).
        </p>
      )}
      {c.months < c.needed && (
        <p role="note">Too few scored months to judge the ranges: {c.needed} are needed first.</p>
      )}
      <p className="muted">{c.probabilities ? 'The ranges have held up well enough that probability statements could be shown.' : 'No probability statements are shown.'} {c.note}</p>
    </section>
  )
}

function BuyRow({ c, outlook, children }: { c: ReviewCard; outlook: MonthlyOutlook | undefined; children: React.ReactNode }) {
  const band = outlook?.band
  return (
    <details className="buy-row">
      <summary>
        <strong>{c.symbol}</strong> {money(c.price)}
        {' · '}
        {c.month ? (
          <>
            last month <span className={c.month.return < 0 ? 'down' : 'up'}>{pct(c.month.return)}</span> (SPY {pct(c.month.spy)})
          </>
        ) : (
          'last month n/a'
        )}
        {' · '}stop {money(c.plan?.stop ?? null)}
        {band && ` · typical month ${pct(band.p16)} to ${pct(band.p84)}`}
      </summary>
      {children}
    </details>
  )
}

function Card({ c, outlook, scenario, onWritten }: { c: ReviewCard; outlook: MonthlyOutlook | undefined; scenario: StoredScenario | undefined; onWritten: (s: StoredScenario) => void }) {
  return (
    <article className="card" aria-label={`Card for ${c.symbol}`}>
      <h3>
        {stock(c.symbol)} <span className="muted">{c.sector ?? ''}</span>
      </h3>
      <p>
        {c.action ?? 'No label'}, score {c.score === null ? '–' : c.score.toFixed(2)}, {money(c.price)}
        {c.price_date ? ` on ${c.price_date}` : ''}.
      </p>
      {c.flags.length > 0 && <p>Flags: {c.flags.join(', ')}.</p>}
      <h4>Why it screened</h4>
      <p>{c.reason ?? 'No reason was saved.'}</p>
      <p className="muted">
        Ranked on the return from 12 months to 1 month ago. The latest month is left out on purpose, so a name can be down lately.
      </p>
      <p>
        {c.month ? (
          <>
            Last month ({c.month.from} to {c.month.to}):{' '}
            <span className={c.month.return < 0 ? 'down' : 'up'}>{pct(c.month.return)}</span>, SPY {pct(c.month.spy)}
            {c.month.return < c.month.spy ? ': it lagged SPY.' : ': it beat SPY.'}
          </>
        ) : (
          'Last month: prices not available.'
        )}
      </p>
      {(c.bull || c.bear) && (
        <ul>
          {c.bull && <li>Bull: {c.bull}{!c.verified && ' (unverified: nothing stored backs this)'}</li>}
          {c.bear && <li>Bear: {c.bear}{!c.verified && ' (unverified: nothing stored backs this)'}</li>}
        </ul>
      )}
      {c.plan ? (
        <>
          <h4>Plan</h4>
          <p>
            Stop {money(c.plan.stop)}, target {c.plan.target === null ? 'none' : money(c.plan.target)}, review{' '}
            {c.plan.review_date ?? '–'}. <em>{c.plan.note}</em>
          </p>
          {c.plan.exits.length > 0 && (
            <>
              <h4>What would change the view</h4>
              <ul>
                {c.plan.exits.map((e) => (
                  <li key={e}>{e}</li>
                ))}
              </ul>
            </>
          )}
        </>
      ) : (
        <p className="muted">No plan was saved for this name.</p>
      )}
      <OutlookBlock o={outlook} />
      {outlook && <ScenarioBlock symbol={c.symbol} found={scenario} onWritten={onWritten} />}
      <h4>Evidence</h4>
      {c.evidence.length === 0 ? (
        <p className="muted">No stored facts are cited. The reason above comes from fixed rules on prices.</p>
      ) : (
        <ul>
          {c.evidence.map((e) => (
            <li key={`${e.source_id}${e.metric}${e.available_at}`}>
              {e.metric}: {e.value ?? '–'} (period {e.period_date ?? '–'}, available {e.available_at}, source {e.source_id})
            </li>
          ))}
        </ul>
      )}
    </article>
  )
}

function Holdings({ data }: { data: ReviewData }) {
  const h = data.holdings
  return (
    <section className="card" aria-label="Holdings check">
      <h2>Your paper holdings against this screen</h2>
      {h.rows.length === 0 ? (
        <p className="muted">
          No paper holdings. Add some on <Link to="/portfolio">Paper portfolio</Link>.
        </p>
      ) : (
        <>
          <div className="table-scroll" role="group" aria-label="Holdings table" tabIndex={0}>
            <table className="ranked" aria-label="Holdings">
              <thead>
                <tr>
                  {['Holding', 'Value', 'Share outside SPY', 'Label', 'Score', 'Stop', 'Review', 'Flags'].map((x) => (
                    <th scope="col" key={x}>
                      {x}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {h.rows.map((r) => (
                  <tr key={r.symbol}>
                    <th scope="row">{stock(r.symbol)}</th>
                    <td>{money(r.value)}</td>
                    <td>{r.share === null ? '–' : pct(r.share, false)}</td>
                    <td>{r.covered ? (r.label ?? '–') : 'Not covered'}</td>
                    <td>{r.score === null ? '–' : r.score.toFixed(2)}</td>
                    <td>{money(r.stop)}</td>
                    <td>{r.review_date ?? '–'}</td>
                    <td>{r.flags.join(', ') || '–'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <h3>By sector</h3>
          <ul>
            {h.sectors.map((s) => (
              <li key={s.sector}>
                {s.sector}: {money(s.value)} ({pct(s.share, false)})
              </li>
            ))}
          </ul>
          {list(h.concentration, 'No position or sector is above its limit (25% and 40% of what is held outside the index fund).')}
          {h.stop_risk && (
            <p>
              If every holding is sold at its own stop you lose {money(h.stop_risk.amount)}, {pct(h.stop_risk.share, false)} of what you hold
              (limit {pct(h.stop_risk.limit, false)}).
              {h.stop_risk.missing.length > 0 &&
                ` ${h.stop_risk.missing.join(', ')} ${h.stop_risk.missing.length === 1 ? 'has' : 'have'} no stop, so the real worst case is larger.`}
            </p>
          )}
          <p className="muted">
            Labels and plans are research from the screen, not an instruction to buy or sell. Compare with the index on{' '}
            <Link to="/portfolio">Paper portfolio</Link>. Correlation between holdings is not worked out.
          </p>
        </>
      )}
    </section>
  )
}

function Scorecard({ record, validated }: { record: TrackRecord | null; validated: boolean | null }) {
  if (!record?.configured) return null
  const s = scorecard(record.weeks)
  return (
    <section className="card" aria-label="Scorecard">
      <h2>Scorecard</h2>
      {s.weeks === 0 ? (
        <p className="muted">No week has finished yet.</p>
      ) : (
        <ul>
          <li>
            {s.weeks} finished weeks, {s.buys} Buys counted, losers included. The picks beat SPY in {s.beat} of them.
          </li>
          <li>
            Average week: picks {pct(s.average)}, SPY {pct(s.spy)}, before costs.
          </li>
          <li>
            Against just buying SPY: the picks {(s.lead ?? 0) >= 0 ? 'led' : 'trailed'} by {pct(Math.abs(s.lead ?? 0), false)} in an average week, and in the worst week
            they trailed by {pct(Math.abs(Math.min(s.worstLag ?? 0, 0)), false)}.{' '}
            {s.tooShort
              ? 'Too few weeks to call this an edge or a miss.'
              : (s.lead ?? 0) > 0 && s.beat * 2 > s.weeks
                ? 'The picks have led SPY, before costs and dividends.'
                : 'The picks have not clearly beaten SPY: buying the index would have done as well or better.'}
          </li>
          <li>
            Of the Buys, {pct(s.winRate, false)} rose. Average win {pct(s.averageWin)}, average loss {pct(s.averageLoss)}.
          </li>
        </ul>
      )}
      {s.tooShort && (
        <p role="note">
          Too few weeks to conclude anything: {MIN_WEEKS} are needed before these figures mean much.
        </p>
      )}
      <p className="muted">
        Validation verdict for momentum: {validated === false ? 'not validated' : validated ? 'validated' : 'unknown'}; its backtest
        passed by a small margin. Drawdown, turnover, dividends and trading costs are not shown.
      </p>
    </section>
  )
}

function Strip({ data, record }: { data: ReviewData; record: TrackRecord | null }) {
  const risk = data.holdings.stop_risk
  const s = record?.configured ? scorecard(record.weeks) : null
  if (!risk && !s?.weeks) return null
  return (
    <ul className="strip">
      {risk && data.holdings.rows.length > 0 && (
        <li className={risk.share > risk.limit ? 'warn' : undefined}>
          Loss if every stop is hit: {pct(risk.share, false)} of what you hold (limit {pct(risk.limit, false)}).
        </li>
      )}
      {s && s.weeks > 0 && s.lead !== null && (
        <li className={s.lead >= 0 ? 'up' : 'down'}>
          Picks {s.lead >= 0 ? 'led' : 'trailed'} SPY by {pct(Math.abs(s.lead), false)} a week on average over {s.weeks} weeks
          {s.tooShort ? ' (too few weeks to judge).' : '.'}
        </li>
      )}
    </ul>
  )
}

export default function Review() {
  const { handleApiError } = useAuth()
  const [data, setData] = useState<ReviewData | null>(null)
  const [record, setRecord] = useState<TrackRecord | null>(null)
  const [monthly, setMonthly] = useState<MonthlyOutlooks | null>(null)
  const [scenarios, setScenarios] = useState<Record<string, StoredScenario>>({})
  const [prediction, setPrediction] = useState<Prediction | null>(null)
  const [noPrediction, setNoPrediction] = useState(false)
  const [error, setError] = useState('')
  const [params] = useSearchParams()
  const [tab, setTab] = useState(() => (params.has('run') || params.has('open') || params.has('past') ? 'reports' : 'overview'))

  useEffect(() => {
    getReview().then(setData, (err: unknown) => {
      handleApiError(err)
      setError(err instanceof ApiError ? err.message : 'The review could not be loaded.')
    })
    getMomentumWeek().then(setRecord, () => setRecord(null))
    getMonthlyOutlook().then(setMonthly, () => setMonthly(null))
    getPrediction().then(setPrediction, () => setNoPrediction(true))
    getScenarios().then((r) => setScenarios(r.scenarios), () => setScenarios({}))
  }, [handleApiError])

  const warned = (data?.holdings.concentration.length ?? 0) > 0
  const tabs: [string, string][] = [
    ['overview', 'Overview'],
    ['buys', `Buy list${data ? ` (${data.cards.length})` : ''}`],
    ['holdings', warned ? 'Holdings (limit passed)' : 'Holdings'],
    ['track', 'Track record'],
    ['prediction', 'Next month'],
    ['reports', 'Reports'],
  ]
  return (
    <div className="page">
      <h1>This week</h1>
      <div role="tablist" aria-label="This week" className="tabs">
        {tabs.map(([id, name]) => (
          <button type="button" role="tab" key={id} id={`tab-${id}`} aria-selected={tab === id} aria-controls={`panel-${id}`}
            className={tab === id ? 'tab active' : 'tab'} onClick={() => setTab(id)}>
            {name}
          </button>
        ))}
      </div>
      {error && <p role="alert">{error}</p>}
      {!data ? (
        !error && <p role="status">Loading.</p>
      ) : (
        <>
          <p className="muted">
            {data.as_of ? `From the momentum report of ${data.as_of}. ` : ''}
            {data.disclosure}
          </p>
          {data.as_of === null ? (
            <p>
              No momentum report yet. Run one under &quot;Run a new report&quot; below.
            </p>
          ) : (
            data.buys === 0 && <p>No Buy candidates this week.</p>
          )}
          <div role="tabpanel" id="panel-overview" aria-labelledby="tab-overview" hidden={tab !== 'overview'}>
            <Alerts data={data} />
            <Strip data={data} record={record} />
            <Changes data={data} />
          </div>
          <div role="tabpanel" id="panel-buys" aria-labelledby="tab-buys" hidden={tab !== 'buys'}>
            {data.cards.length === 0 && <p className="muted">No Buy candidates this week.</p>}
            {data.cards.map((c) => (
              <BuyRow key={c.symbol} c={c} outlook={monthly?.outlooks[c.symbol]}>
                <Card c={c} outlook={monthly?.outlooks[c.symbol]} scenario={scenarios[c.symbol]} onWritten={(s) => setScenarios((all) => ({ ...all, [c.symbol]: s }))} />
              </BuyRow>
            ))}
          </div>
          <div role="tabpanel" id="panel-holdings" aria-labelledby="tab-holdings" hidden={tab !== 'holdings'}>
            <Holdings data={data} />
          </div>
          <div role="tabpanel" id="panel-track" aria-labelledby="tab-track" hidden={tab !== 'track'}>
            <Scorecard record={record} validated={data.validated} />
            <Calibration data={monthly} />
          </div>
          <div role="tabpanel" id="panel-prediction" aria-labelledby="tab-prediction" hidden={tab !== 'prediction'}>
            <PredictionCard data={prediction} missing={noPrediction} />
          </div>
        </>
      )}
      <div role="tabpanel" id="panel-reports" aria-labelledby="tab-reports" hidden={tab !== 'reports'}>
        <Weekly embedded />
      </div>
    </div>
  )
}
