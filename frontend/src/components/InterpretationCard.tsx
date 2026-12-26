import type { Interpretation, ReadingPoint } from '../api'
import { Card } from './ui'

const TONES = { usable: 'success', caution: 'warning', not_usable: 'error', unknown: 'warning' }
const MARKS = { good: '良好', info: '', caution: '注意', problem: '問題' }

function Points({ title, items }: { title: string; items: ReadingPoint[] }) {
  if (items.length === 0) return null
  return (
    <>
      <h3>{title}</h3>
      <ul>
        {items.map((item, index) => (
          <li key={index}>
            {MARKS[item.kind] && <strong>{MARKS[item.kind]}：</strong>}
            {item.text}
          </li>
        ))}
      </ul>
    </>
  )
}

/** The analysis in plain language, written by the server's fixed rules. */
export function InterpretationCard({ reading }: { reading: Interpretation }) {
  return (
    <Card title="結果解讀" note="依固定規則由下方的分析結果產生，不使用 AI。影響大小為模型預測值，不是實測值。">
      <div className={`notice ${TONES[reading.level]}`}>
        <strong>{reading.verdict}</strong>
      </div>
      <Points title="模型是否可信" items={reading.reliability} />
      <Points title="因子的影響" items={reading.effects} />
      {reading.next_steps.length > 0 && (
        <>
          <h3>建議的下一步</h3>
          <ol>
            {reading.next_steps.map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ol>
        </>
      )}
    </Card>
  )
}
