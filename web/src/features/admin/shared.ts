import type { Schemas } from '../../api/client'
import { EMPTY, seoulDay } from '../../lib/format'
import type { Tone } from '../../ui'

export const MAINTENANCE_KIND_LABEL: Record<Schemas['MaintenanceKind'], string> = {
  ENGINE_OIL: '엔진오일/필터',
  AIR_CLEANER: '에어클리너',
  CABIN_FILTER: '에어컨 필터',
  BRAKE_OIL: '브레이크 오일',
  TIRE: '타이어',
}

export const MAINTENANCE_KINDS = Object.keys(MAINTENANCE_KIND_LABEL) as Schemas['MaintenanceKind'][]

export const MAINTENANCE_STATE: Record<Schemas['MaintenanceStatus']['state'], { label: string; tone: Tone; order: number }> = {
  OVERDUE: { label: '교체 초과', tone: 'danger', order: 0 },
  DUE_SOON: { label: '교체 임박', tone: 'warning', order: 1 },
  OK: { label: '정상', tone: 'success', order: 2 },
  NOT_SET: { label: '주기 미설정', tone: 'neutral', order: 3 },
}

/** 서버의 live_state 하나로 모든 화면이 같은 말을 쓴다. 색은 시간표와 같다(운행 중 초록, 예약 파랑). */
export const LIVE_STATE: Record<NonNullable<Schemas['Vehicle']['live_state']>, { label: string; tone: Tone }> = {
  IN_USE: { label: '운행 중', tone: 'success' },
  RESERVED: { label: '예약 중', tone: 'info' },
  AVAILABLE: { label: '사용 가능', tone: 'neutral' },
  ARCHIVED: { label: '보관', tone: 'neutral' },
}

export const ACTOR_LABEL: Record<Schemas['AuditLog']['actor_type'], string> = {
  EMPLOYEE: '사원',
  ADMIN: '관리자',
  AI: 'AI',
  SYSTEM: '시스템',
  MCP: 'MCP',
}

/** 디자인 가이드 2장 차트 색 순서 */
export const CHART_COLORS = ['#003B90', '#2F6FE0', '#10B981', '#F59E0B', '#6E96E3', '#8B5CF6', '#F43F5E', '#94A3B8'] as const

/** 서울 기준 이번 달 1일과 말일(YYYY-MM-DD) */
export function currentMonthRange() {
  const today = seoulDay()
  const [y, m] = today.split('-').map(Number)
  const lastDay = new Date(Date.UTC(y, m, 0)).getUTCDate()
  return {
    from: `${y}-${String(m).padStart(2, '0')}-01`,
    to: `${y}-${String(m).padStart(2, '0')}-${String(lastDay).padStart(2, '0')}`,
  }
}

export type RangePreset = 'ALL' | 'TODAY' | 'DAY' | 'WEEK' | 'MONTH'

/** 서울 오늘을 끝으로 하는 기간. DAY는 하루 전부터, MONTH는 한 달 전 같은 날(그 달에 없으면 말일)부터 */
export function presetRange(preset: RangePreset): { from: string; to: string } {
  const today = seoulDay()
  if (preset === 'ALL') return { from: '', to: '' }
  const [y, m, d] = today.split('-').map(Number)
  const start = new Date(Date.UTC(y, m - 1, d))
  if (preset === 'DAY') start.setUTCDate(d - 1)
  else if (preset === 'WEEK') start.setUTCDate(d - 7)
  else if (preset === 'MONTH') {
    const lastOfPrev = new Date(Date.UTC(y, m - 1, 0)).getUTCDate()
    start.setUTCMonth(m - 2, Math.min(d, lastOfPrev))
  }
  return { from: preset === 'TODAY' ? today : start.toISOString().slice(0, 10), to: today }
}

export const formatLiters = (value: number | null | undefined) =>
  value == null ? EMPTY : `${value.toLocaleString('ko-KR', { maximumFractionDigits: 3 })} L`

export const formatMs = (value: number | null | undefined) =>
  value == null ? EMPTY : `${value.toLocaleString('ko-KR')} ms`

export const formatUsd = (value: number | null | undefined) =>
  value == null ? EMPTY : `$${value.toLocaleString('en-US', { minimumFractionDigits: 4, maximumFractionDigits: 4 })}`

export function summarizeDiff(value: Record<string, unknown> | null | undefined): string {
  if (!value) return EMPTY
  const entries = Object.entries(value)
  if (entries.length === 0) return EMPTY
  return entries
    .map(([k, v]) => `${k}: ${v == null ? EMPTY : typeof v === 'object' ? JSON.stringify(v) : String(v)}`)
    .join(', ')
}
