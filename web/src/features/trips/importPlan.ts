import type { Schemas } from '../../api/client'
import type { Trip } from './queries'

export type ImportRow = {
  key: string
  file: File
  previewUrl: string
  /** 파일명 N-K에서 읽은 번호와 순서 */
  n: number | null
  k: 1 | 2 | null
  /** 첫 시도에 만들어 재시도에도 쓴다 */
  photoId: string
  tripId: string
  target?: string
  vehicleId?: string
  employeeId?: string
  phase: 'idle' | 'hashing' | 'registering' | 'uploading' | 'analyzing' | 'done' | 'error'
  message?: string
  summary?: string
  resultTripId?: string
  analysis?: Schemas['AnalysisStatus']
  km?: number | null
}

export type Plan = { target: string; vehicleId: string; employeeId: string }
export type RememberedTrips = Record<number, string>

const rememberedKey = (apiUrl: string) => `bizdrive:import-trips:${apiUrl.replace(/\/+$/, '')}`

export function loadRememberedTrips(apiUrl: string): RememberedTrips {
  try {
    const raw = typeof localStorage === 'undefined' ? null : localStorage.getItem(rememberedKey(apiUrl))
    if (!raw) return {}
    const parsed = JSON.parse(raw) as unknown
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return {}
    const out: RememberedTrips = {}
    for (const [key, val] of Object.entries(parsed)) {
      const n = Number(key)
      if (Number.isInteger(n) && n >= 1 && typeof val === 'string' && val) out[n] = val
    }
    return out
  } catch {
    return {}
  }
}

export function rememberTrip(apiUrl: string, n: number, tripId: string): RememberedTrips {
  const next = { ...loadRememberedTrips(apiUrl), [n]: tripId }
  try {
    if (typeof localStorage !== 'undefined') localStorage.setItem(rememberedKey(apiUrl), JSON.stringify(next))
  } catch { /* 저장소를 쓸 수 없는 환경에서는 무시한다 */ }
  return next
}

export function parseName(name: string): { n: number | null; k: 1 | 2 | null } {
  const match = /^\s*(\d+)\s*-\s*([12])(?!\d)/.exec(name)
  return match ? { n: Number(match[1]), k: Number(match[2]) as 1 | 2 } : { n: null, k: null }
}

/** 법인차량 목록 순서대로 N번째(1부터 시작) 차량 */
export function vehicleByOrder(n: number, vehicles: Schemas['Vehicle'][]) {
  if (!Number.isInteger(n) || n < 1) return null
  const corporate = vehicles.filter((v) => v.kind === 'CORPORATE')
  return corporate[n - 1] ?? null
}

export function suggest(
  row: ImportRow,
  rows: ImportRow[],
  vehicles: Schemas['Vehicle'][],
  open: Trip[],
  remembered: RememberedTrips = {},
): { target: string; vehicleId: string } {
  const none = { target: 'skip', vehicleId: '' }
  if (row.n == null || row.k == null) return none
  const vehicle = vehicleByOrder(row.n, vehicles)
  const vehicleId = vehicle?.id ?? ''
  if (row.k === 1) return { target: 'new', vehicleId }
  const start = rows.find((r) => r.n === row.n && r.k === 1)
  if (start) return { target: `row:${start.key}`, vehicleId }
  const rememberedTripId = remembered[row.n]
  if (rememberedTripId) {
    const matched = open.find((t) => t.id === rememberedTripId)
    if (matched) return { target: `trip:${matched.id}`, vehicleId: matched.vehicle.id }
  }
  if (!vehicle) return none
  const trip = open.filter((t) => t.vehicle.id === vehicle.id).sort((a, b) => b.started_at.localeCompare(a.started_at))[0]
  return trip ? { target: `trip:${trip.id}`, vehicleId: vehicle.id } : none
}

export function plans(
  rows: ImportRow[],
  vehicles: Schemas['Vehicle'][],
  open: Trip[],
  defaultEmployee: string,
  remembered: RememberedTrips = {},
) {
  const map = new Map<string, Plan>()
  for (const row of rows) {
    const s = suggest(row, rows, vehicles, open, remembered)
    map.set(row.key, { target: row.target ?? s.target, vehicleId: row.vehicleId ?? s.vehicleId, employeeId: row.employeeId ?? defaultEmployee })
  }
  return map
}

/** 보낼 수 없는 이유. 보낼 수 있거나 보내지 않는 줄은 null */
export function problem(plan: Plan, all: Map<string, Plan>, rows: ImportRow[], open: Trip[]): string | null {
  if (plan.target === 'skip') return null
  if (plan.target === 'new') return !plan.vehicleId ? '차량을 고르세요' : !plan.employeeId ? '사용자를 고르세요' : null
  if (plan.target.startsWith('row:')) {
    const key = plan.target.slice(4)
    return rows.some((r) => r.key === key) && all.get(key)?.target === 'new' ? null : '연결한 줄이 새 운행이 아닙니다'
  }
  return open.some((t) => `trip:${t.id}` === plan.target) ? null : '진행 중인 운행이 아닙니다'
}

const TYPES: Record<string, string> = { jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png', heic: 'image/heic', heif: 'image/heif', webp: 'image/webp' }
export function contentType(file: File): Schemas['UploadRequest']['content_type'] {
  const type = Object.values(TYPES).includes(file.type) ? file.type : TYPES[file.name.split('.').pop()?.toLowerCase() ?? '']
  if (!type) throw new Error('지원하지 않는 사진 형식입니다')
  return type as Schemas['UploadRequest']['content_type']
}
