import { get, type BackupStatus } from '../api'
import { date } from '../format'
import { useLoad } from '../hooks'
import { Card, Loading } from './ui'

const useBackup = () => useLoad('backup', () => get<BackupStatus>('system/backup'))

const problem = (status: BackupStatus) =>
  (status.error && `${status.error}。`) ?? (status.last ? '最近一天沒有新的備份。' : '還沒有任何備份。')

/** Shown to administrators only when something is wrong. */
export function BackupAlert() {
  const { data } = useBackup()
  if (!data?.configured || data.healthy) return null
  return (
    <div className="notice error" role="alert">
      自動備份異常：{problem(data)}
      {data.last && `最後一次成功備份是 ${date(data.last)}。`}
      請檢查伺服器的備份服務與磁碟空間。
    </div>
  )
}

export function BackupCard() {
  const { data, error } = useBackup()
  return (
    <Card title="自動備份" note="每份備份產生後都會解壓並檢查。請定期把備份複製到另一台設備。">
      {!data ? (
        <Loading error={error} />
      ) : !data.configured ? (
        <p>此伺服器沒有設定自動備份。</p>
      ) : (
        <p>
          <strong>{data.healthy ? '正常' : `異常：${problem(data)}`}</strong>
          <br />
          {data.last
            ? `最後備份 ${date(data.last)}，${((data.size ?? 0) / 1024 / 1024).toFixed(1)} MB；目前保留 ${data.count} 份。`
            : '目前沒有備份。'}
        </p>
      )}
    </Card>
  )
}
