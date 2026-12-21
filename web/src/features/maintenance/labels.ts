import type { Schemas } from '../../api/client'
import type { Tone } from '../../ui'
import { LIVE_STATE } from '../admin/shared'
import type { VehiclePlace } from './useFleetStatus'

export const GAUGE_LABEL: Record<Schemas['MaintenanceStatus']['state'], string> = { OK: '양호', DUE_SOON: '임박', OVERDUE: '초과', NOT_SET: '미설정' }

export const PLACE_LABEL: Record<VehiclePlace['state'], { label: string; tone: Tone }> = {
  IN_USE: LIVE_STATE.IN_USE,
  RESERVED: LIVE_STATE.RESERVED,
  IDLE: LIVE_STATE.AVAILABLE,
}

