import type { Design } from '../api'

type Pair = [string, string]

/** Choose interactions. Effects that the design cannot tell apart are named and locked. */
export function InteractionPicker(props: {
  design: Design
  value: Pair[]
  onChange: (pairs: Pair[]) => void
}) {
  const { design, value, onChange } = props
  const names = design.factors.map((factor) => factor.name)
  const chains = design.details.alias_chains ?? []
  const label = (pair: Pair) => pair.join('×')
  const chosen = value.map(label)
  const pairs = names.flatMap((a, i) => names.slice(i + 1).map((b): Pair => [a, b]))
  return (
    <fieldset className="criterion">
      <legend>納入的交互作用</legend>
      {pairs.map((pair) => {
        const name = label(pair)
        const aliases = (chains.find((chain) => chain.includes(name)) ?? []).filter((item) => item !== name)
        const checked = chosen.includes(name)
        const blocked = aliases.find((item) => names.includes(item) || chosen.includes(item))
        return (
          <label className="check" key={name}>
            <input
              type="checkbox"
              checked={checked}
              disabled={!checked && blocked !== undefined}
              onChange={(event) =>
                onChange(event.target.checked ? [...value, pair] : value.filter((item) => label(item) !== name))
              }
            />
            <span>
              {name}
              {aliases.length > 0 && <small className="note"> 與 {aliases.join('、')} 混淆</small>}
            </span>
          </label>
        )
      })}
      {chains.length > 0 && (
        <p className="note">互相混淆的效應無法分辨，只能擇一納入；請依工程判斷選擇較合理的一個。</p>
      )}
    </fieldset>
  )
}
