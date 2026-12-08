import type { PaperAccount } from './api/client'

export interface Year {
  year: string
  short: number
  long: number
  tax: number
  washes: number
}

/** US netting: a loss of one kind offsets a gain of the other. Rates are in percent. */
export function taxByYear(sales: PaperAccount['sales'], shortRate: number, longRate: number): Year[] {
  const years = [...new Set(sales.map((s) => s.sold.slice(0, 4)))].sort().reverse()
  return years.map((year) => {
    const found = sales.filter((s) => s.sold.startsWith(year))
    const sum = (long: boolean) => found.filter((s) => s.long_term === long).reduce((t, s) => t + s.gain, 0)
    const short = sum(false)
    const long = sum(true)
    const total = short + long
    const tax =
      total <= 0 ? 0 : short < 0 ? total * longRate : long < 0 ? total * shortRate : short * shortRate + long * longRate
    return { year, short, long, tax: tax / 100, washes: found.filter((s) => s.wash).length }
  })
}
