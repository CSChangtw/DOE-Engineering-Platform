import { useMemo } from 'react'
import { get, type Design } from '../api'
import { AnalysisTab } from '../components/AnalysisTab'
import { DesignDetails } from '../components/DesignDetails'
import { DataTab } from '../components/DataTab'
import { OptimizeTab } from '../components/OptimizeTab'
import { ReportTab } from '../components/ReportTab'
import { SIGNAL_METHODS, SignalTab } from '../components/SignalTab'
import { RunTable } from '../components/RunTable'
import { Card, Loading, Tabs, Warnings } from '../components/ui'
import { by, date, METHOD_NAMES } from '../format'
import { useLoad } from '../hooks'
import { group, loadMeasurements } from '../measurements'

export function DesignPage({ id, tab }: { id: string; tab: string }) {
  const design = useLoad(id, () => get<Design>(`designs/${id}`))
  const measurements = useLoad(id, () => loadMeasurements(id))
  const datasets = useMemo(() => measurements.data && group(measurements.data), [measurements.data])
  if (!design.data) return <Loading error={design.error} />
  const data = design.data

  return (
    <>
      <div className="crumbs">
        <a href="#/">專案</a> / <a href={`#/projects/${data.project_id}`}>{data.project_id}</a> / {id}
      </div>
      <h1>{METHOD_NAMES[data.method_id]}</h1>
      <p className="note">
        {data.design_size} 次試驗；建立於 {date(data.created_at)}
        {by(data.created_by)}
        {data.random_seed !== null && `；亂數種子 ${data.random_seed}`}
      </p>
      <Tabs
        current={`designs/${id}/${tab}`}
        items={[
          { path: `designs/${id}/runs`, label: '試驗組合' },
          { path: `designs/${id}/data`, label: '試驗數據' },
          { path: `designs/${id}/analysis`, label: '統計分析' },
          { path: `designs/${id}/optimize`, label: '最佳化' },
          { path: `designs/${id}/report`, label: '報告' },
        ]}
      />
      {tab === 'runs' && (
        <Card title="試驗組合" note={
            data.method_id === 'D00'
              ? '試驗順序是登錄時的順序；輸入數據時請對應相同的配比。'
              : '請依試驗順序進行，順序已隨機化時不要自行重排。'
          }>
          <RunTable runs={data.design_matrix} factors={data.factors} />
          <Warnings items={data.warnings} />
          <DesignDetails details={data.details} />
        </Card>
      )}
      {tab !== 'runs' && !datasets && <Loading error={measurements.error} />}
      {tab === 'data' && datasets && (
        <DataTab design={data} datasets={datasets} reload={measurements.reload} />
      )}
      {tab === 'analysis' && datasets && <AnalysisTab design={data} datasets={datasets} />}
      {tab === 'analysis' && datasets && SIGNAL_METHODS.includes(data.method_id) && (
        <SignalTab design={data} datasets={datasets} />
      )}
      {tab === 'report' && datasets && <ReportTab design={data} />}
      {tab === 'optimize' && datasets && <OptimizeTab design={data} datasets={datasets} />}
    </>
  )
}
