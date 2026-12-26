import { useRoute } from './hooks'
import { AnalysisPage } from './pages/AnalysisPage'
import { ConfirmationPage } from './pages/ConfirmationPage'
import { DesignPage } from './pages/DesignPage'
import { NewDesignPage } from './pages/NewDesignPage'
import { OptimizationPage } from './pages/OptimizationPage'
import { ProjectPage } from './pages/ProjectPage'
import { ProjectsPage } from './pages/ProjectsPage'

function Page({ route }: { route: string[] }) {
  const [section, id, tab] = route
  if (!section) return <ProjectsPage />
  if (section === 'projects' && id && tab === 'new-design') return <NewDesignPage key={id} id={id} />
  if (section === 'projects' && id) return <ProjectPage key={id} id={id} />
  if (section === 'designs' && id) return <DesignPage key={id} id={id} tab={tab ?? 'runs'} />
  if (section === 'analysis' && id) return <AnalysisPage key={id} id={id} />
  if (section === 'optimization' && id) return <OptimizationPage key={id} id={id} />
  if (section === 'confirmations' && id) return <ConfirmationPage key={id} id={id} />
  return (
    <p>
      找不到此頁面。<a href="#/">回到專案列表</a>
    </p>
  )
}

export function App() {
  const route = useRoute()
  return (
    <>
      <header className="top">
        <a href="#/">DOE 工程材料實驗平台</a>
      </header>
      <main>
        <Page route={route} />
      </main>
    </>
  )
}
