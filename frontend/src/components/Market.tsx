import { createContext, useContext, useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { getMarket } from '../api/client'
import type { MarketOverview } from '../api/client'

const REFRESH_MS = 15 * 60 * 1000

interface State {
  data: MarketOverview | null
  /** True when the latest request failed. */
  failed: boolean
}

const Market = createContext<State>({ data: null, failed: false })

export const useMarket = () => useContext(Market)

/** One request for the bar and the page, repeated every 15 minutes while the app is open. */
export function MarketProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>({ data: null, failed: false })
  useEffect(() => {
    let live = true
    const load = () =>
      getMarket().then(
        (data) => live && setState({ data, failed: false }),
        () => live && setState((s) => ({ data: s.data, failed: true })),
      )
    void load()
    const timer = window.setInterval(() => void load(), REFRESH_MS)
    return () => {
      live = false
      window.clearInterval(timer)
    }
  }, [])
  return <Market.Provider value={state}>{children}</Market.Provider>
}

export const price = (v: number) => v.toLocaleString('en-US', { style: 'currency', currency: 'USD' })

const signed = (v: number) => `${v > 0 ? '+' : ''}${v.toFixed(2)}`

/** Green for a rise and red for a fall, with the sign so that colour is not the only cue. */
export function Change({ value, amount }: { value: number; amount?: number }) {
  const percent = `${signed(value)}%`
  return (
    <span className={value > 0 ? 'up' : value < 0 ? 'down' : undefined}>
      {amount === undefined ? percent : `${signed(amount)} (${percent})`}
    </span>
  )
}

export const asOf = (iso: string) =>
  new Date(iso).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })

/** "at close Dec 7", or the time of the data while the session is running. */
export const when = (data: { as_of: string; closed?: boolean }) =>
  data.closed
    ? `at close ${new Date(data.as_of).toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'America/New_York' })}`
    : `as of ${asOf(data.as_of)}`

export function IndexBar() {
  const { data, failed } = useMarket()
  if (!data?.indices.length) return null
  return (
    <section className="index-bar" aria-label="Market indices">
      <ul>
        {data.indices.map((i) => (
          <li key={i.symbol}>
            <strong>{i.name}</strong> <Change value={i.change_pct} amount={i.change} />{' '}
            <small>
              {i.symbol} {price(i.price)}
            </small>
          </li>
        ))}
      </ul>
      <small>
        ETFs tracking each index{data.as_of && ` · ${when({ ...data, as_of: data.as_of })}`}
        {(failed || data.stale) && ' · could not refresh'}
      </small>
    </section>
  )
}
