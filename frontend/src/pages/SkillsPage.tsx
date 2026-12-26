import { get, type Skill } from '../api'
import { Card, Loading } from '../components/ui'
import { ORIGINS, SKILL_CATEGORIES } from '../format'
import { useLoad } from '../hooks'

export function SkillsPage() {
  const { data, error } = useLoad('skills', () => get<Skill[]>('skills'))
  if (!data) return <Loading error={error} />
  return (
    <>
      <h1>AI Skill</h1>
      <Card
        title="AI 助理的作業規範"
        note="AI 先看到名稱與說明，需要時才載入全文。Skill 只影響 AI 的做法與說明，不影響平台的計算。"
      >
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>編號</th>
                <th>名稱</th>
                <th>分類</th>
                <th>說明</th>
                <th>使用版本</th>
                <th>狀態</th>
              </tr>
            </thead>
            <tbody>
              {data.map((skill) => (
                <tr key={skill.skill_id} className={skill.enabled ? undefined : 'old'}>
                  <td>{skill.skill_id}</td>
                  <td>
                    <a href={`#/skills/${skill.skill_id}`}>{skill.name}</a>
                  </td>
                  <td>{SKILL_CATEGORIES[skill.category] ?? skill.category}</td>
                  <td>{skill.description}</td>
                  <td>
                    {skill.version}（{ORIGINS[skill.origin]}）{skill.newer && <small>平台有較新的 {skill.newer}</small>}
                  </td>
                  <td>{skill.enabled ? '啟用' : '已停用'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  )
}
