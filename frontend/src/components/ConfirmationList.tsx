import type { ConfirmationSummary } from '../api'
import { by, CONFIRMATION_STATUS, date, num } from '../format'
import { Card } from './ui'

export function ConfirmationList({ items }: { items: ConfirmationSummary[] }) {
  return (
    <Card title="確認試驗紀錄">
      {items.length === 0 ? (
        <p className="note">還沒有確認試驗。</p>
      ) : (
        <ul className="list">
          {items.map((item) => (
            <li key={item.confirmation_id}>
              <div>
                <a href={`#/confirmations/${item.confirmation_id}`}>
                  {Object.entries(item.settings)
                    .map(([name, value]) => `${name} ${typeof value === 'number' ? num(value) : value}`)
                    .join('、')}
                </a>
                <small>{date(item.created_at)}{by(item.created_by)}</small>
              </div>
              <small>{CONFIRMATION_STATUS[item.status]}</small>
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}
