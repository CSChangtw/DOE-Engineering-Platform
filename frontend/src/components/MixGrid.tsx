import { useState } from 'react'
import { ApiError, type FactorSpec, type Setting } from '../api'
import { num, parseNumber, withUnit } from '../format'
import { useAction } from '../hooks'
import { ErrorBox, Field } from './ui'

export interface MixTarget {
  key: string
  label: string
  planned: Record<string, Setting>
  current?: Record<string, number>
}

/** Enter actual proportions by batch. Only rows with something typed in are saved. */
export function MixGrid(props: {
  factors: FactorSpec[]
  targets: MixTarget[]
  readOnly?: boolean
  onSave: (rows: { target: MixTarget; actual: Record<string, number> }[], reason: string | null) => Promise<void>
}) {
  const names = props.factors.filter((factor) => factor.type !== 'categorical').map((factor) => factor.name)
  const [typed, setTyped] = useState<Record<string, Record<string, string>>>({})
  const [reason, setReason] = useState('')
  const action = useAction()
  const changed = props.targets.filter((target) => names.some((name) => typed[target.key]?.[name]?.trim()))
  const correcting = changed.some((target) => target.current)

  async function submit() {
    const rows = changed.map((target) => {
      const actual: Record<string, number> = {}
      for (const name of names) {
        const value = parseNumber(typed[target.key]?.[name] ?? '')
        if (value !== null && !Number.isFinite(value)) throw new ApiError(`${target.label}的${name}不是數值。`)
        actual[name] = value ?? target.current?.[name] ?? Number(target.planned[name])
      }
      return { target, actual }
    })
    await props.onSave(rows, correcting ? reason.trim() : null)
    setTyped({})
    setReason('')
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        void action.run(submit)
      }}
    >
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>拌次</th>
              {names.map((name) => (
                <th key={name}>{withUnit(name, props.factors)}</th>
              ))}
              <th>狀態</th>
            </tr>
          </thead>
          <tbody>
            {props.targets.map((target) => (
              <tr key={target.key}>
                <td>{target.label}</td>
                {names.map((name) => (
                  <td key={name}>
                    <input
                      disabled={props.readOnly}
                      inputMode="decimal"
                      aria-label={`${target.label} ${name}`}
                      placeholder={num(target.current?.[name] ?? Number(target.planned[name]), 6)}
                      value={typed[target.key]?.[name] ?? ''}
                      onChange={(event) =>
                        setTyped({
                          ...typed,
                          [target.key]: { ...typed[target.key], [name]: event.target.value },
                        })
                      }
                    />
                    {target.current && target.current[name] !== target.planned[name] && (
                      <small>預定 {num(Number(target.planned[name]), 6)}</small>
                    )}
                  </td>
                ))}
                <td>{target.current ? '已登錄' : '依預定值'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {correcting && (
        <div className="form" style={{ marginTop: 12 }}>
          <Field label="更正原因" hint="修改已登錄的配比時必填，原值會保留">
            <input required value={reason} onChange={(event) => setReason(event.target.value)} />
          </Field>
        </div>
      )}
      {!props.readOnly && (
        <div className="actions">
          <button className="primary" disabled={action.busy || changed.length === 0}>
            保存 {changed.length} 個拌次的實際配比
          </button>
        </div>
      )}
      <ErrorBox error={action.error} />
    </form>
  )
}
