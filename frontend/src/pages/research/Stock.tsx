import { useEffect, useState } from 'react'
import { getStock } from '../../api/client'
import type { NameResult, StockEntry, StockHistory } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'
import { AnalysisResult, useAnalysis } from '../../components/Analysis'
import { PriceCard } from '../../components/PriceChart'
import { Badges, hasUnconfirmed, notValidated, reportName, rules, runScores, score, UNCONFIRMED_NOTE, UnconfirmedHeadlines } from '../../components/results'

const source = (e: StockEntry) =>
  e.kind === 'weekly' ? reportName(e.mode, e.shortlist, e.team) : 'Your ticker report'

function Latest({ asOf, name, mode }: { asOf: string; name: NameResult; mode: string | undefined }) {
  const strategy = rules(mode)
  return (
    <div className="card">
      <h2>
        Latest {strategy ? `${strategy.name} call` : 'research'}, as of {asOf}
      </h2>
      {strategy && <p className="callout">{notValidated(strategy.name)}</p>}
      <p>
        {name.action ?? 'No call'}, score {score(name.score)}
      </p>
      {name.screen_rank != null && (
        <p className="muted">
          {strategy?.rank ?? 'Screen rank'} {name.screen_rank}
          {name.sector && `, ${name.sector}`}
        </p>
      )}
      {runScores(name) && <p className="muted">Runs: {runScores(name)}</p>}
      <Badges
        skipped={false}
        news={strategy ? undefined : name.data.news.status}
        newsReason={name.data.news.reason}
        unstable={name.unstable}
        nearThreshold={name.near_threshold}
        unconfirmed={hasUnconfirmed(name)}
        lowEvidence={name.low_evidence}
      />
      {[
        ['Reason', name.reason],
        ['Bull case', name.bull_case],
        ['Bear case', name.bear_case],
      ].map(
        ([label, text]) =>
          text && (
            <div key={label}>
              <h3>{label}</h3>
              <p className="prose">{text}</p>
            </div>
          ),
      )}
      {hasUnconfirmed(name) && (
        <>
          <h3>Unconfirmed headlines</h3>
          <p className="muted">{UNCONFIRMED_NOTE}</p>
          <UnconfirmedHeadlines news={name.data.news} />
        </>
      )}
    </div>
  )
}

/** One symbol across the saved reports this user may see. Opening it never starts a report. */
export default function Stock({ symbol }: { symbol: string }) {
  const { handleApiError } = useAuth()
  const [history, setHistory] = useState<StockHistory | null>(null)
  const [error, setError] = useState<string | null>(null)
  const analysis = useAnalysis()
  const finished = analysis.state.phase === 'completed'

  useEffect(() => {
    let current = true
    getStock(symbol).then(
      (found) => {
        if (current) setHistory(found)
      },
      (err: unknown) => {
        handleApiError(err)
        if (current) setError(err instanceof Error && err.message ? err.message : 'Something went wrong. Please try again.')
      },
    )
    return () => {
      current = false
    }
  }, [symbol, handleApiError, finished])

  const shown = history?.symbol ?? symbol.toUpperCase()

  return (
    <section className="page stock">
      <h1>{shown}</h1>
      {error && <p role="alert">{error}</p>}
      {history && <PriceCard key={history.symbol} symbol={history.symbol} asOf={history.latest?.as_of} />}
      <div className="card" hidden={error !== null}>
        <h2>History</h2>
        <p className="muted">Research only, not investment advice.</p>
        {history === null ? (
          !error && <p className="muted">Loading…</p>
        ) : history.entries.length === 0 ? (
          <p className="muted empty">No saved report you can see covers {shown} yet.</p>
        ) : (
          <div className="table-scroll" role="group" aria-label="History table" tabIndex={0}>
            <table className="ranked">
              <thead>
                <tr>
                  <th scope="col">As of</th>
                  <th scope="col">Report</th>
                  <th scope="col">Action</th>
                  <th scope="col">Score</th>
                </tr>
              </thead>
              <tbody>
                {history.entries.map((e) => (
                  <tr key={e.report_id}>
                    <th scope="row">{e.as_of}</th>
                    <td className="reason">
                      {source(e)}
                      {e.skip_reason && <div>{e.skip_reason}</div>}
                      <div>
                        <Badges skipped={e.status === 'skipped'} news={rules(e.mode) ? undefined : e.news} unconfirmed={e.unconfirmed > 0} />
                      </div>
                    </td>
                    <td>{e.action ?? 'No call'}</td>
                    <td>{score(e.score)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <button type="button" disabled={analysis.running} onClick={() => analysis.run(shown)}>
          Analyze {shown}
        </button>
        {analysis.running && analysis.symbol !== shown && <p className="muted">{analysis.symbol} is being analyzed.</p>}
      </div>
      {analysis.symbol === shown && <AnalysisResult analysis={analysis} />}
      {history?.latest && <Latest asOf={history.latest.as_of} name={history.latest.name} mode={history.latest.mode} />}
    </section>
  )
}
