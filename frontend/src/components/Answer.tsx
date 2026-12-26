import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

// No links or images: an answer must not be able to lead a reader, or their browser, elsewhere.
const ALLOWED = [
  'p', 'strong', 'em', 'del', 'code', 'pre', 'blockquote', 'br', 'hr', 'ul', 'ol', 'li',
  'h1', 'h2', 'h3', 'h4', 'table', 'thead', 'tbody', 'tr', 'th', 'td',
]

export function Answer({ text }: { text: string }) {
  return (
    <div className="answer">
      <Markdown
        remarkPlugins={[remarkGfm]}
        allowedElements={ALLOWED}
        unwrapDisallowed
        components={{
          h1: 'h3',
          h2: 'h3',
          h4: 'h3',
          table: ({ children }) => (
            <div className="scroll">
              <table>{children}</table>
            </div>
          ),
        }}
      >
        {text}
      </Markdown>
    </div>
  )
}
