import { useCallback, useState } from 'react'

/** Browser-only preferences. Storage can be unavailable (private mode), so failures are ignored. */
export function usePreference<T>(key: string, fallback: T, valid: (v: unknown) => v is T) {
  const read = (): T => {
    try {
      const stored: unknown = JSON.parse(window.localStorage.getItem(key) ?? 'null')
      return valid(stored) ? stored : fallback
    } catch {
      return fallback
    }
  }
  const [entry, setEntry] = useState(() => ({ key, value: read() }))
  if (entry.key !== key) setEntry({ key, value: read() })

  const set = useCallback(
    (value: T) => {
      setEntry({ key, value })
      try {
        window.localStorage.setItem(key, JSON.stringify(value))
      } catch {
        // keep the choice for this page only
      }
    },
    [key],
  )

  return [entry.value, set] as const
}
