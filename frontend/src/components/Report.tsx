import { useRef, useState } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

/** Level-two headings outside code fences, as plain text, for the section buttons. */
function sections(markdown: string): string[] {
  return markdown
    .replace(/^```[\s\S]*?^```/gm, '')
    .split('\n')
    .flatMap((line) => /^## +(.+?)\s*$/.exec(line)?.[1] ?? [])
    .map((title) => title.replace(/[*_`]/g, ''))
}

/** The text without each thesis's "Citations:" list. Code blocks are left as they are. */
export function withoutCitations(markdown: string): string {
  let fenced = false
  let dropping = false
  return markdown
    .split('\n')
    .filter((line) => {
      if (line.startsWith('```')) fenced = !fenced
      if (!fenced && /^- Citations:\s*$/.test(line)) dropping = true
      else if (dropping && !/^\s+- /.test(line)) dropping = false
      return !dropping
    })
    .join('\n')
}

function download(markdown: string, name: string) {
  const url = URL.createObjectURL(new Blob([markdown], { type: 'text/markdown' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `${name}.md`
  link.click()
  URL.revokeObjectURL(url)
}

/** Renders markdown without raw HTML: embedded tags are dropped, never parsed. */
export default function Report({ markdown: saved, name = 'report' }: { markdown: string; name?: string }) {
  const markdown = withoutCitations(saved)
  const body = useRef<HTMLElement>(null)
  const [copied, setCopied] = useState<'yes' | 'no' | null>(null)
  const titles = sections(markdown)

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(markdown) // absent on plain http away from localhost
      setCopied('yes')
    } catch {
      setCopied('no')
    }
  }

  return (
    <>
      <div className="toolbar">
        <button type="button" className="secondary" onClick={() => void copy()}>
          {copied === 'yes' ? 'Copied' : copied === 'no' ? 'Copy failed' : 'Copy'}
        </button>
        <button type="button" className="secondary" onClick={() => download(markdown, name)}>
          Download
        </button>
        <button type="button" className="secondary" onClick={() => window.print()}>
          Print
        </button>
      </div>
      {titles.length > 1 && (
        <nav className="chips" aria-label="Report sections">
          {titles.map((title, i) => (
            <button
              type="button"
              className="chip"
              key={`${i}-${title}`}
              onClick={() => body.current?.querySelectorAll('h2')[i]?.scrollIntoView({ behavior: 'smooth' })}
            >
              {title}
            </button>
          ))}
        </nav>
      )}
      <article className="report" ref={body}>
        <Markdown
          skipHtml
          remarkPlugins={[remarkGfm]}
          disallowedElements={['img']}
          components={{
            a: ({ href, children }) => (
              <a href={href} target="_blank" rel="noopener noreferrer">
                {children}
              </a>
            ),
            table: ({ children }) => (
              <div className="table-scroll">
                <table>{children}</table>
              </div>
            ),
          }}
        >
          {markdown}
        </Markdown>
      </article>
    </>
  )
}
