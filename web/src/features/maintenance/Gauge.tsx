import type { Schemas } from '../../api/client'
import { GAUGE_LABEL } from './labels'

type State = Schemas['MaintenanceStatus']['state']

const STROKE: Record<State, string> = { OK: 'stroke-brand', DUE_SOON: 'stroke-warning-fg', OVERDUE: 'stroke-danger', NOT_SET: 'stroke-blue-200' }
const TEXT: Record<State, string> = { OK: 'text-brand', DUE_SOON: 'text-warning-fg', OVERDUE: 'text-danger-fg', NOT_SET: 'text-muted' }

const R = 52
const ARC = Math.PI * R

/** 반원 게이지. 채워진 길이는 교체 주기까지 남은 비율이다 */
export function Gauge({ state, remaining }: { state: State; remaining: number }) {
  const ratio = state === 'NOT_SET' ? 0 : state === 'OVERDUE' ? 1 : Math.min(1, Math.max(0, remaining))
  return (
    <div className="relative h-[72px] w-[120px] shrink-0" role="img" aria-label={`상태 ${GAUGE_LABEL[state]}`}>
      <svg viewBox="0 0 120 66" className="absolute inset-0 size-full" fill="none" strokeWidth="9" strokeLinecap="round">
        <path d="M8 60 A52 52 0 0 1 112 60" className="stroke-blue-100" />
        {ratio > 0 && <path d="M8 60 A52 52 0 0 1 112 60" className={STROKE[state]} strokeDasharray={`${ARC * ratio} ${ARC}`} />}
      </svg>
      <span className={`absolute inset-x-0 bottom-1 text-center text-sub font-semibold ${TEXT[state]}`}>{GAUGE_LABEL[state]}</span>
    </div>
  )
}
