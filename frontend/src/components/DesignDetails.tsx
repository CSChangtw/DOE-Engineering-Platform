import type { DesignPreview } from '../api'
import { roman } from '../format'

/** How the design was constructed, for methods where that limits what can be concluded. */
export function DesignDetails({ details }: { details: DesignPreview['details'] }) {
  if (details.array) {
    return (
      <p className="note">
        直交表 {details.array}；
        {Object.entries(details.columns ?? {})
          .map(([name, column]) => `${name} 用第 ${column} 欄`)
          .join('、')}
        。
      </p>
    )
  }
  if (details.mixture) {
    return <p className="note">每個配方的成分合計為 {details.mixture.total}。</p>
  }
  if (!details.alias_chains) return null
  const shared = details.alias_chains.filter((chain) => chain.length > 1)
  return (
    <>
      <p className="note">
        解析度 {roman(details.resolution!)}；產生方式：{details.generators!.join('；')}。
      </p>
      {shared.length > 0 && (
        <details>
          <summary>互相混淆、無法分辨的效應（{shared.length} 組）</summary>
          <ul>
            {shared.map((chain) => (
              <li key={chain[0]}>{chain.join(' ＝ ')}</li>
            ))}
          </ul>
        </details>
      )}
    </>
  )
}
