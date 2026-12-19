import type { Schemas } from '../api/client'
import type { Tone } from '.'

type Label = { label: string; tone: Tone }
export const ANALYSIS: Record<Schemas['AnalysisStatus'], Label> = {
  AWAITING_UPLOAD: { label: '사진 전송 대기', tone: 'neutral' },
  QUEUED: { label: '읽는 중', tone: 'info' },
  ANALYZING: { label: '읽는 중', tone: 'info' },
  RECOGNIZED: { label: '인식 완료', tone: 'success' },
  NEEDS_CHECK: { label: '확인 필요', tone: 'warning' },
}
export const REVIEW: Record<Schemas['ReviewStatus'], Label> = {
  UNCONFIRMED: { label: '미확인', tone: 'warning' },
  CONFIRMED: { label: '확인', tone: 'success' },
}
export const SEVERITY: Record<Schemas['Issue']['severity'], Tone> = { ERROR: 'danger', WARNING: 'warning', INFO: 'info' }
export const VEHICLE_KIND: Record<Schemas['VehicleKind'], string> = { CORPORATE: '법인', PERSONAL: '개인' }
export const CARD: Record<Schemas['CardType'], string> = { CORPORATE: '법인카드', PERSONAL: '개인카드' }
