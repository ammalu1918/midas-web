import Tabs from '../../components/Tabs'
import { useCallback, useEffect, useState } from 'react'
import { getTokenUsage } from '../../api/client'
import type { TokenUsage, UsageReport } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'
import { reportName, rules } from '../../components/results'

const number = (v: number) => v.toLocaleString('en-US')
const money = (v: number) =>
  v > 0 && v < 0.005 ? 'under $0.01' : v.toLocaleString('en-US', { style: 'currency', currency: 'USD' })

const input = (u: TokenUsage) => u.input_tokens + u.cache_write_tokens + u.cache_read_tokens

const label = (r: UsageReport) =>
  r.kind === 'weekly' ? reportName(r.mode, r.shortlist, r.team) : `Ticker report, ${r.symbol ?? 'unknown'}`

const type = (r: UsageReport) => {
  if (r.kind === 'ticker') return 'Ticker reports'
  const strategy = rules(r.mode)
  if (strategy) return `Weekly ${strategy.name}`
  return r.team ? 'Weekly balanced, agent team' : 'Weekly balanced'
}

/** Rule-based strategies ask no model, so their cost is known even where nothing was counted. */
const free = (r: UsageReport) => r.usage === null && rules(r.mode) !== undefined

function total(reports: UsageReport[]) {
  const counted = reports.flatMap((r) => (r.usage ? [r.usage] : []))
  const sum = (value: (u: TokenUsage) => number) => counted.reduce((found, u) => found + value(u), 0)
  return {
    calls: sum((u) => u.calls),
    input: sum(input),
    cached: sum((u) => u.cache_read_tokens),
    output: sum((u) => u.output_tokens),
    cost: sum((u) => u.cost_usd ?? 0),
    unpriced: counted.filter((u) => u.cost_usd === null).length,
    uncounted: reports.filter((r) => r.usage === null && !free(r)).length,
  }
}

function ByType({ reports }: { reports: UsageReport[] }) {
  const types = [...new Set(reports.map(type))].sort()
  return (
    <div className="table-scroll" role="group" aria-label="By report type table" tabIndex={0}>
      <table className="ranked" aria-label="By report type">
        <thead>
          <tr>
            {['Report type', 'Reports', 'Input tokens', 'Output tokens', 'Estimated cost', 'Not recorded'].map((h) => (
              <th scope="col" key={h}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {types.map((name) => {
            const group = reports.filter((r) => type(r) === name)
            const sums = total(group)
            return (
              <tr key={name}>
                <th scope="row">{name}</th>
                <td>{group.length}</td>
                <td>{number(sums.input)}</td>
                <td>{number(sums.output)}</td>
                <td>{sums.uncounted === group.length ? '–' : money(sums.cost)}</td>
                <td>{sums.uncounted}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function Row({ report }: { report: UsageReport }) {
  const u = report.usage
  const missing = free(report) ? 'No model' : 'Not recorded'
  return (
    <tr>
      <th scope="row">
        {label(report)}
        <small className="muted"> {report.mine ? 'requested by you' : 'shared'}</small>
      </th>
      <td>{report.completed_at.slice(0, 10)}</td>
      <td>{u ? u.model : '–'}</td>
      <td>{u ? number(u.calls) : '–'}</td>
      <td>{u ? number(input(u)) : '–'}</td>
      <td>{u ? number(u.output_tokens) : '–'}</td>
      <td>{u ? (u.cost_usd === null ? 'No price for this model' : money(u.cost_usd)) : missing}</td>
    </tr>
  )
}

export default function Costs() {
  const { handleApiError } = useAuth()
  const [reports, setReports] = useState<UsageReport[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [period, setPeriod] = useState<'all' | 'month'>('all')

  const load = useCallback(
    () =>
      getTokenUsage().then(
        (found) => {
          setReports(found.reports)
          setError(null)
        },
        (err: unknown) => {
          handleApiError(err)
          setError(err instanceof Error && err.message ? err.message : 'Something went wrong. Please try again.')
        },
      ),
    [handleApiError],
  )

  useEffect(() => {
    void load()
  }, [load])

  const month = new Date().toISOString().slice(0, 7)
  const shown = (reports ?? []).filter((r) => period === 'all' || r.completed_at.startsWith(month))
  const sums = total(shown)

  return (
    <section className="page">
      <h1>Token costs</h1>
      <Tabs
        label="Token costs"
        before={
          <div className="card">
            <p className="muted">
              What producing each report asked of the model. Costs are estimates at list price; your model provider's bill is
              the authority. Research reused from an earlier report costs nothing again.
            </p>
            <label>
              Period{' '}
              <select value={period} onChange={(e) => setPeriod(e.target.value as 'all' | 'month')}>
                <option value="all">All time</option>
                <option value="month">This month</option>
              </select>
            </label>
            {error && (
              <div role="alert">
                <p>{error}</p>
                <button type="button" className="secondary" onClick={() => void load()}>
                  Try again
                </button>
              </div>
            )}
            {reports === null ? (
              !error && <p className="muted">Loading token counts…</p>
            ) : shown.length === 0 ? (
              <p className="muted empty">Saved reports will appear here.</p>
            ) : (
              <>
                <dl className="tiles">
                  {(
                    [
                      ['Estimated cost', money(sums.cost)],
                      ['Model calls', number(sums.calls)],
                      ['Input tokens', number(sums.input)],
                      ['Of which from cache', number(sums.cached)],
                      ['Output tokens', number(sums.output)],
                    ] as const
                  ).map(([name, value]) => (
                    <div className="tile" key={name}>
                      <dt>{name}</dt>
                      <dd>{value}</dd>
                    </div>
                  ))}
                </dl>
                {(sums.uncounted > 0 || sums.unpriced > 0) && (
                  <p className="callout" role="note">
                    These totals are incomplete.
                    {sums.uncounted > 0 && ` ${sums.uncounted} reports have no token count, as those made before counting do not.`}
                    {sums.unpriced > 0 && ` ${sums.unpriced} reports used a model with no price here.`}
                  </p>
                )}
              </>
            )}
          </div>
        }
        tabs={[
          {
            id: 'type',
            name: 'Types',
            content: reports && shown.length > 0 && <ByType reports={shown} />,
          },
          {
            id: 'report',
            name: 'Reports',
            content: reports && shown.length > 0 && (
              <>
                <div className="table-scroll" role="group" aria-label="By report table" tabIndex={0}>
                  <table className="ranked" aria-label="By report">
                    <thead>
                      <tr>
                        {['Report', 'Made', 'Model', 'Calls', 'Input tokens', 'Output tokens', 'Estimated cost'].map((h) => (
                          <th scope="col" key={h}>
                            {h}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {shown.map((r) => (
                        <Row key={r.id} report={r} />
                      ))}
                    </tbody>
                  </table>
                </div>
              <p className="muted">
                Counts cover the reports you can see: shared weekly reports and your own ticker reports. Runs that failed and
                reports since deleted are not included.
              </p>
              </>
            ),
          },
        ]}
      />
    </section>
  )
}
