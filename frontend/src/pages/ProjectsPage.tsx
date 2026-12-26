import { useState } from 'react'
import { getAll, post, type Project } from '../api'
import { useUser } from '../auth'
import { BackupAlert } from '../components/BackupCard'
import { Card, ErrorBox, Field, Loading } from '../components/ui'
import { ROLES } from '../format'
import { go, useAction, useLoad } from '../hooks'

export function ProjectsPage() {
  const projects = useLoad('projects', () => getAll<Project>('projects'))
  const user = useUser()
  const create = useAction()
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')

  return (
    <>
      <h1>研究專案</h1>
      {user.role === 'admin' && <BackupAlert />}
      <Card title="建立專案">
        <form
          onSubmit={(event) => {
            event.preventDefault()
            void create.run(async () => {
              const project = await post<Project>('projects', {
                name,
                description: description.trim() || null,
              })
              go(`projects/${project.project_id}`)
            })
          }}
        >
          <div className="form">
            <Field label="專案名稱">
              <input value={name} onChange={(e) => setName(e.target.value)} maxLength={200} required />
            </Field>
            <Field label="說明（選填）">
              <input value={description} onChange={(e) => setDescription(e.target.value)} />
            </Field>
          </div>
          <div className="actions">
            <button className="primary" disabled={create.busy || !name.trim()}>
              建立專案
            </button>
          </div>
          <ErrorBox error={create.error} />
        </form>
      </Card>
      <Card title="專案列表">
        {!projects.data ? (
          <Loading error={projects.error} />
        ) : projects.data.length === 0 ? (
          <p className="note">還沒有專案。可以建立新專案，或請專案負責人把您加入。</p>
        ) : (
          <ul className="list">
            {[...projects.data].reverse().map((project) => (
              <li key={project.project_id}>
                <div>
                  <a href={`#/projects/${project.project_id}`}>{project.name}</a>
                  {project.description && <small>{project.description}</small>}
                </div>
                <small>
                  {ROLES[project.role]}　{project.project_id}
                </small>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  )
}
