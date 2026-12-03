import Markdown from 'react-markdown'

/** Renders markdown without raw HTML: embedded tags are dropped, never parsed. */
export default function Report({ markdown }: { markdown: string }) {
  return (
    <article className="report">
      <Markdown
        skipHtml
        disallowedElements={['img']}
        components={{
          a: ({ href, children }) => (
            <a href={href} target="_blank" rel="noopener noreferrer">
              {children}
            </a>
          ),
        }}
      >
        {markdown}
      </Markdown>
    </article>
  )
}
