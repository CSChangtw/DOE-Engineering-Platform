import logo from './assets/logo.png'
import { AuthGate, signOut, useUser } from './auth'
import { AuditTable } from './components/AuditTable'
import { BackupCard } from './components/BackupCard'
import { Card, ErrorBox } from './components/ui'
import { useAction, useRoute } from './hooks'
import { AccountPage } from './pages/AccountPage'
import { AnalysisPage } from './pages/AnalysisPage'
import { AssistantPage } from './pages/AssistantPage'
import { ConversationPage } from './pages/ConversationPage'
import { ConfirmationPage } from './pages/ConfirmationPage'
import { DesignPage } from './pages/DesignPage'
import { NewDesignPage } from './pages/NewDesignPage'
import { OptimizationPage } from './pages/OptimizationPage'
import { SignalPage } from './pages/SignalPage'
import { SkillPage } from './pages/SkillPage'
import { SkillsPage } from './pages/SkillsPage'
import { ProjectPage } from './pages/ProjectPage'
import { ProjectsPage } from './pages/ProjectsPage'
import { UsersPage } from './pages/UsersPage'

function Page({ route }: { route: string[] }) {
  const [section, id, tab] = route
  const user = useUser()
  if (!section) return <ProjectsPage />
  if (section === 'projects' && id && tab === 'new-design') return <NewDesignPage key={id} id={id} />
  if (section === 'projects' && id && tab === 'assistant') return <AssistantPage key={id} id={id} />
  if (section === 'assistant' && id) return <ConversationPage key={id} id={id} />
  if (section === 'projects' && id) return <ProjectPage key={id} id={id} />
  if (section === 'designs' && id) return <DesignPage key={id} id={id} tab={tab ?? 'runs'} />
  if (section === 'analysis' && id) return <AnalysisPage key={id} id={id} />
  if (section === 'signals' && id) return <SignalPage key={id} id={id} />
  if (section === 'optimization' && id) return <OptimizationPage key={id} id={id} />
  if (section === 'confirmations' && id) return <ConfirmationPage key={id} id={id} />
  if (section === 'skills' && id) return <SkillPage key={id} id={id} />
  if (section === 'skills') return <SkillsPage />
  if (section === 'account') return <AccountPage />
  if (section === 'users' && user.role === 'admin') return <UsersPage />
  if (section === 'audit' && user.role === 'admin') {
    return (
      <>
        <h1>系統操作紀錄</h1>
        <BackupCard />
        <Card title="所有專案、帳號與登入">
          <AuditTable path="audit" />
        </Card>
      </>
    )
  }
  return (
    <p>
      找不到此頁面。<a href="#/">回到專案列表</a>
    </p>
  )
}

function Menu() {
  const user = useUser()
  const action = useAction()
  return (
    <nav className="menu">
      {user.role === 'admin' && (
        <>
          <a href="#/users">使用者</a>
          <a href="#/skills">AI Skill</a>
          <a href="#/audit">操作紀錄</a>
        </>
      )}
      <a href="#/account">{user.display_name}</a>
      <button className="small" disabled={action.busy} onClick={() => void action.run(signOut)}>
        登出
      </button>
      <ErrorBox error={action.error} />
    </nav>
  )
}

export function App() {
  const route = useRoute()
  const title = (
    <a className="brand" href="#/">
      <img src={logo} alt="" width="36" height="36" />
      DOE 工程材料實驗平台
    </a>
  )
  return (
    <AuthGate title={title}>
      <header className="top">
        {title}
        <Menu />
      </header>
      <main>
        <Page route={route} />
      </main>
    </AuthGate>
  )
}
