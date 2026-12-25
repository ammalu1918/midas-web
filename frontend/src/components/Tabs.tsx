import { useId, useState } from 'react'
import type { ReactNode } from 'react'

export interface TabItem {
  id: string
  name: string
  content: ReactNode
}

/** Panels stay mounted and are only hidden, so what is typed or running in one survives a switch. */
/** The bar goes first, so it sits at the top of the page; `before` is shared content between the bar and the panels. */
export default function Tabs({ label, tabs, initial, before }: { label: string; tabs: TabItem[]; initial?: string; before?: ReactNode }) {
  const base = useId()
  const [current, setCurrent] = useState(initial ?? tabs[0]?.id)
  return (
    <>
      <div role="tablist" aria-label={label} className="tabs">
        {tabs.map((t) => (
          <button
            type="button"
            role="tab"
            key={t.id}
            id={`${base}-tab-${t.id}`}
            aria-selected={current === t.id}
            aria-controls={`${base}-panel-${t.id}`}
            className={current === t.id ? 'tab active' : 'tab'}
            onClick={() => setCurrent(t.id)}
          >
            {t.name}
          </button>
        ))}
      </div>
      {before}
      {tabs.map((t) => (
        <div role="tabpanel" key={t.id} id={`${base}-panel-${t.id}`} aria-labelledby={`${base}-tab-${t.id}`} hidden={current !== t.id}>
          {t.content}
        </div>
      ))}
    </>
  )
}
