import { get, getAll, remove, type Constraint, type DesignSummary, type Factor, type Project } from '../api'
import { MembersCard } from '../components/MembersCard'
import { ConstraintsCard } from '../components/ConstraintsCard'
import { FactorForm } from '../components/FactorForm'
import { Card, ErrorBox, Loading } from '../components/ui'
import { by, date, METHOD_NAMES } from '../format'
import { useAction, useLoad } from '../hooks'

export function describeFactor(factor: Factor): string {
  const parts = factor.type === 'mixture' ? ['配方成分'] : []
  if (factor.low != null) parts.push(`${factor.low} 至 ${factor.high}`)
  if (factor.levels) parts.push(`水準：${factor.levels.join('、')}`)
  if (factor.limit_min != null) parts.push(`可行下限 ${factor.limit_min}`)
  if (factor.limit_max != null) parts.push(`可行上限 ${factor.limit_max}`)
  return parts.join('；')
}

export function ProjectPage({ id }: { id: string }) {
  const { data, error, reload } = useLoad(id, async () => {
    const [project, factors, constraints, designs] = await Promise.all([
      get<Project>(`projects/${id}`),
      get<Factor[]>(`projects/${id}/factors`),
      get<Constraint[]>(`projects/${id}/constraints`),
      getAll<DesignSummary>(`designs?project_id=${id}`),
    ])
    return { project, factors, constraints, designs }
  })
  const action = useAction()
  if (!data) return <Loading error={error} />
  const { project, factors, constraints, designs } = data
  const canEdit = project.role !== 'viewer'

  return (
    <>
      <div className="crumbs">
        <a href="#/">專案</a> / {project.project_id}
      </div>
      <h1>{project.name}</h1>
      {project.description && <p className="note">{project.description}</p>}

      <p>
        <a className="button" href={`#/projects/${id}/assistant`}>
          詢問 AI 助理
        </a>
      </p>

      <Card title="因子" note="刪除因子不影響已建立的設計；要修改時請刪除後重新新增。">
        {factors.length > 0 && (
          <ul className="list">
            {factors.map((factor) => (
              <li key={factor.factor_id}>
                <div>
                  <strong>{factor.name}</strong>
                  {factor.unit && `（${factor.unit}）`}
                  <small>{describeFactor(factor)}</small>
                </div>
                {canEdit && <button
                  className="small"
                  disabled={action.busy}
                  onClick={() => {
                    if (!window.confirm(`確定要刪除因子「${factor.name}」嗎？`)) return
                    void action.run(async () => {
                      await remove(`projects/${id}/factors/${factor.factor_id}`)
                      await reload()
                    })
                  }}
                >
                  刪除
                </button>}
              </li>
            ))}
          </ul>
        )}
        <ErrorBox error={action.error} />
        {canEdit && (
          <>
            <h3>新增因子</h3>
            <FactorForm projectId={id} onAdded={() => void reload()} />
          </>
        )}
      </Card>

      <ConstraintsCard
        projectId={id}
        factors={factors}
        constraints={constraints}
        canEdit={canEdit}
        reload={reload}
      />

      <Card title="實驗設計">
        {designs.length === 0 ? (
          <p className="note">還沒有設計。新增因子後即可產生設計。</p>
        ) : (
          <ul className="list">
            {[...designs].reverse().map((design) => (
              <li key={design.design_id}>
                <div>
                  <a href={`#/designs/${design.design_id}`}>
                    {METHOD_NAMES[design.method_id]}（{design.design_size} 次試驗）
                  </a>
                  <small>{date(design.created_at)}{by(design.created_by)}</small>
                </div>
                <small>{design.design_id}</small>
              </li>
            ))}
          </ul>
        )}
        {canEdit && factors.length > 0 && (
          <div className="actions">
            <a className="button primary" href={`#/projects/${id}/new-design`}>
              產生新設計
            </a>
          </div>
        )}
      </Card>
      <MembersCard projectId={id} role={project.role} reload={reload} />
    </>
  )
}
