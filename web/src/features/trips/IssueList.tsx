import type { Schemas } from '../../api/client'
import { Badge } from '../../ui'
import { SEVERITY } from '../../ui/status'

const BOX = { ERROR: 'bg-danger-bg text-danger-fg', WARNING: 'bg-warning-bg text-warning-fg', INFO: 'bg-info-bg text-info-fg' }
const NAME = { ERROR: '오류', WARNING: '경고', INFO: '참고' }
const ORDER = { ERROR: 0, WARNING: 1, INFO: 2 }

export function IssueList({ issues }: { issues: Schemas['Issue'][] }) {
  if (issues.length === 0) return null
  const sorted = [...issues].sort((a, b) => ORDER[a.severity] - ORDER[b.severity])
  return (
    <ul className="mb-6 flex flex-col gap-2" aria-label="경고">
      {sorted.map((issue, index) => (
        <li key={`${issue.code}-${index}`} className={`flex flex-wrap items-center gap-3 rounded-control px-4 py-3 text-label ${BOX[issue.severity]}`}>
          <Badge tone={SEVERITY[issue.severity]}>{NAME[issue.severity]}</Badge>
          <span className="min-w-0 flex-1">{issue.message}</span>
        </li>
      ))}
    </ul>
  )
}
