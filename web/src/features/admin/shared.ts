import type { Schemas } from '../../api/client'
import { EMPTY, seoulDay } from '../../lib/format'
import type { Tone } from '../../ui'

export const MAINTENANCE_KIND_LABEL: Record<Schemas['MaintenanceKind'], string> = {
  ENGINE_OIL: '엔진오일',
  TIRE: '타이어',
}

export const MAINTENANCE_STATE: Record<Schemas['MaintenanceStatus']['state'], { label: string; tone: Tone; order: number }> = {
  OVERDUE: { label: '교체 초과', tone: 'danger', order: 0 },
  DUE_SOON: { label: '교체 임박', tone: 'warning', order: 1 },
  OK: { label: '정상', tone: 'success', order: 2 },
  NOT_SET: { label: '주기 미설정', tone: 'neutral', order: 3 },
}

export const VEHICLE_STATUS: Record<Schemas['Vehicle']['status'], { label: string; tone: Tone }> = {
  ACTIVE: { label: '사용 중', tone: 'success' },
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
export const CHART_COLORS = ['#003B90', '#38BDF8', '#10B981', '#F59E0B', '#6E96E3', '#8B5CF6', '#F43F5E', '#94A3B8'] as const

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

export const formatLiters = (value: number | null | undefined) =>
  value == null ? EMPTY : `${value.toLocaleString('ko-KR', { maximumFractionDigits: 1 })} L`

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
