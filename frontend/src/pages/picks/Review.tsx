import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, getMomentumWeek, getReview } from '../../api/client'
import type { Review as ReviewData, ReviewCard, TrackRecord } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'
import { MIN_WEEKS, scorecard } from '../../scorecard'

const money = (v: number | null) => (v === null ? '–' : v.toLocaleString('en-US', { style: 'currency', currency: 'USD' }))
const pct = (v: number | null, signed = true) => (v === null ? '–' : `${signed && v > 0 ? '+' : ''}${(v * 100).toFixed(2)}%`)
const stock = (symbol: string) => <Link to={`/stocks/${encodeURIComponent(symbol)}`}>{symbol}</Link>
const list = (items: string[], empty: string) => (items.length === 0 ? <p className="muted">{empty}</p> : <ul>{items.map((i) => <li key={i}>{i}</li>)}</ul>)

function Changes({ data }: { data: ReviewData }) {
  const c = data.changes
  if (!c) return null
  const none = !c.added.length && !c.dropped.length && !c.labels.length && !c.scores.length && !c.flags.length
  return (
    <section className="card" aria-label="What changed">
      <h2>What changed since last week</h2>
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
  )
}

function Alerts({ data }: { data: ReviewData }) {
  return (
    <section className="card" aria-label="Alerts">
      <h2>Alerts</h2>
      {data.alerts.length === 0 ? (
        <p className="muted">Nothing needs a look: no stop reached, no review date, no broken thesis, no data gap.</p>
      ) : (
        <ul>
          {data.alerts.map((a) => (
            <li key={a.text}>
              <strong>{a.kind}</strong>: {a.text}
            </li>
          ))}
        </ul>
      )}
      <p className="muted">Worked out from what is saved each time you open this page. A condition shows once and goes when it clears.</p>
    </section>
  )
}

function Card({ c }: { c: ReviewCard }) {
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
        passed by a small margin. Drawdown and turnover are not shown. See <Link to="/track-record">Track record</Link>.
      </p>
    </section>
  )
}

export default function Review() {
  const { handleApiError } = useAuth()
  const [data, setData] = useState<ReviewData | null>(null)
  const [record, setRecord] = useState<TrackRecord | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    getReview().then(setData, (err: unknown) => {
      handleApiError(err)
      setError(err instanceof ApiError ? err.message : 'The review could not be loaded.')
    })
    getMomentumWeek().then(setRecord, () => setRecord(null))
  }, [handleApiError])

  return (
    <div className="page">
      <h1>Weekly review</h1>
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
              No momentum report yet. Run one on <Link to="/weekly">Weekly top 10</Link>.
            </p>
          ) : (
            data.buys === 0 && <p>No Buy candidates this week.</p>
          )}
          <Alerts data={data} />
          <Changes data={data} />
          {data.cards.map((c) => (
            <Card key={c.symbol} c={c} />
          ))}
          <Holdings data={data} />
          <Scorecard record={record} validated={data.validated} />
        </>
      )}
    </div>
  )
}
