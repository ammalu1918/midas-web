export const TICKER_PATTERN = /^(?=.{1,8}$)[A-Za-z]+(\.[A-Za-z]+)?$/
export const INVALID_TICKER_MESSAGE = 'Enter a valid ticker symbol, e.g. AAPL or BRK.B'
const MAX_LENGTH = 8

/** The upper-case symbol, or null when it is not a valid ticker. */
export function normaliseTicker(raw: string): string | null {
  const value = raw.trim()
  if (value.length > MAX_LENGTH || !TICKER_PATTERN.test(value)) return null
  return value.toUpperCase()
}
