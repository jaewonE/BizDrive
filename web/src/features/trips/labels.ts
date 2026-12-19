import type { Schemas } from '../../api/client'

export const CHECK_REASON: Record<NonNullable<Schemas['Photo']['check_reason']>, string> = {
  ENGINES_DISAGREE: '1차와 2차 판독이 다릅니다',
  WEAK_EVIDENCE: '판독 근거가 약합니다',
  UNREADABLE: '계기판을 읽지 못했습니다',
  VLM_DISABLED: '2차 판독이 꺼져 있습니다',
  LIMIT_REACHED: '2차 판독 하루 한도에 도달했습니다',
  SYSTEM_ERROR: '판독 중 오류가 났습니다',
}
export const PHASE: Record<Schemas['Phase'], string> = { DEPARTURE: '출발', ARRIVAL: '도착' }
export const TRIP_STATUS: Record<Schemas['TripStatus'], string> = { IN_PROGRESS: '진행 중', COMPLETED: '완료', CANCELLED: '취소' }
export const OUTCOME: Record<Schemas['Attempt']['outcome'], string> = { ACCEPTED: '채택', ESCALATED: '2차로 넘김', REJECTED: '기각', ERROR: '오류' }
export const ENGINE: Record<Schemas['Attempt']['engine'], string> = { CPU_OCR: 'CPU OCR', VLM: 'AI(terra)', TEXTRACT: 'Textract' }
export const ODO_SOURCE: Record<NonNullable<Schemas['Trip']['departure_odo_source']>, string> = { AI: 'AI', EMPLOYEE: '직원 입력', ADMIN: '관리자 입력' }
export const ACTOR: Record<Schemas['AuditLog']['actor_type'], string> = { EMPLOYEE: '직원', ADMIN: '관리자', AI: 'AI', SYSTEM: '시스템', MCP: 'MCP' }
export const FIELD: Record<string, string> = {
  departure_odo_km: '출발 ODO', arrival_odo_km: '도착 ODO', started_at: '출발 일시', ended_at: '도착 일시', origin: '출발지', destination: '목적지',
  waypoints: '경유지', project_id: '프로젝트', document_no: '업무 문서번호', review_status: '확인 상태', status: '상태', fuel_cost: '유류비', toll: '통행료',
  parking: '주차비', per_diem: '일비', holiday_work: '휴일근무', etc_amount: '기타 금액', note: '비고', client_name: '거래처', work_type: '근무 구분',
  account_title: '계정과목', account: '비용 계정', sub_account: '세부계정', vehicle_id: '차량', liters: '주유량', amount: '금액', card_type: '카드', version: '버전',
}

const parts = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
/** datetime-local 입력칸 값(서울 시각) */
export function toLocalInput(value: string | null | undefined) {
  if (!value) return ''
  const p = Object.fromEntries(parts.formatToParts(new Date(value)).map((part) => [part.type, part.value]))
  return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}`
}
export const fromLocalInput = (value: string) => (value ? `${value}:00+09:00` : null)
