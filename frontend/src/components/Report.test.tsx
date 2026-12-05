import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import Report, { withoutCitations } from './Report'

const text = `## Theses

### AAPL

- Score: 0.30
- Bull: Earnings are growing.
- Citations:
  - fact:1:income:2026-09-26@2026-11-03: income = 1.0 (available 2026-11-03)
  - price:1:close:2026-11-30@2026-11-30: close = 354.0 (available 2026-11-30)

### MSFT

- Bear: Costs are rising.
- Citations:
- Score: 0.10
`

describe('report text', () => {
  it('leaves out the citation lists and keeps everything around them', () => {
    const shown = withoutCitations(text)
    expect(shown).not.toMatch(/Citations|fact:|price:1/)
    for (const kept of ['Earnings are growing.', '### MSFT', 'Costs are rising.', '- Score: 0.10']) {
      expect(shown).toContain(kept)
    }
  })

  it('leaves code blocks alone', () => {
    const code = '```\n- Citations:\n  - kept\n```'
    expect(withoutCitations(code)).toBe(code)
  })

  it('does not render them', () => {
    render(<Report markdown={text} />)
    expect(screen.getByText(/Earnings are growing/)).toBeInTheDocument()
    expect(screen.queryByText(/fact:1/)).not.toBeInTheDocument()
  })
})
