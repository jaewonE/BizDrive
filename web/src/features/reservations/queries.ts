import { useQuery } from '@tanstack/react-query'
import { ApiError, api, unwrap, type Schemas } from '../../api/client'
import { seoulIso } from '../../lib/format'
import { addDays, dayOf, timeOf } from './time'

/** 앱에서 만든 예약과 운행 시작이 웹에 바로 보이도록 짧게 다시 받는다 */
export const LIVE_POLL_MS = 5_000
export const LIVE = { refetchInterval: LIVE_POLL_MS, refetchOnWindowFocus: true } as const

export type Reservation = Schemas['Reservation']
export type VehicleRef = Schemas['VehicleRef']
export type VehicleUsage = Schemas['VehicleUsage']
export type VehicleWithUsage = VehicleRef & { usage?: VehicleUsage | null }

export const RESERVATIONS = ['reservations'] as const

export const useCorporateVehicles = () =>
  useQuery({
    queryKey: ['vehicles', 'corporate'],
    queryFn: () => unwrap(api.GET('/v1/vehicles', { params: { query: { kind: 'CORPORATE' } } })),
    ...LIVE,
  })

export type ListParams = { from: string; to: string; vehicleId?: string; mine?: boolean }

export const useReservations = (params: ListParams) =>
  useQuery({
    queryKey: [...RESERVATIONS, params],
    queryFn: () =>
      unwrap(api.GET('/v1/reservations', {
        params: { query: { from: params.from, to: params.to, vehicle_id: params.vehicleId, mine: params.mine || undefined } },
      })),
    ...LIVE,
  })

export type VehicleTrip = Schemas['VehicleTrip']

export const useVehicleTrips = (params: { from: string; to: string }) =>
  useQuery({
    queryKey: ['vehicle-trips', params],
    queryFn: () => unwrap(api.GET('/v1/vehicles/trips', { params: { query: params } })),
    ...LIVE,
  })

export type Overlap = { message: string; conflicts: Reservation[]; available: VehicleRef[] }

export function overlapOf(error: unknown): Overlap | null {
  if (!(error instanceof ApiError) || error.code !== 'RESERVATION_OVERLAP') return null
  return {
    message: error.message,
    conflicts: Array.isArray(error.body.conflicts) ? (error.body.conflicts as Reservation[]) : [],
    available: Array.isArray(error.body.available_vehicles) ? (error.body.available_vehicles as VehicleRef[]) : [],
  }
}

export const isInUse = (error: unknown) => error instanceof ApiError && error.code === 'VEHICLE_IN_USE'

/** 운행 중이면 "운행 중 · 이름 · 09:30 출발" */
export const inUseLabel = (usage: VehicleUsage | null | undefined) =>
  usage?.state === 'IN_USE' ? `운행 중 · ${usage.employee_name} · ${timeOf(usage.starts_at)} 출발` : null

export const isVersionConflict = (error: unknown) => error instanceof ApiError && error.code === 'VERSION_CONFLICT'

/** 충돌한 예약의 최신 값. 시간이나 차량이 바뀌어 찾지 못하면 null */
export async function fetchLatest(reservation: Reservation): Promise<Reservation | null> {
  const list = await unwrap(api.GET('/v1/reservations', {
    params: { query: {
      from: seoulIso(addDays(dayOf(reservation.starts_at), -30)),
      to: seoulIso(addDays(dayOf(reservation.ends_at), 31)),
      include_cancelled: true,
    } },
  }))
  return list.find((item) => item.id === reservation.id) ?? null
}

export const vehicleLabel = (vehicle: VehicleRef) => `${vehicle.model} ${vehicle.plate_no}`

/** 시작한 예약에 예약자가 아직 출발하지 않았으면 출발 대기, 끝날 때까지 출발하지 않았으면 미이용 */
export const reservationState = (r: Reservation): { label: string; tone: 'success' | 'warning' | 'neutral' } =>
  r.use_state === 'WAITING' ? { label: '출발 대기', tone: 'warning' }
    : r.use_state === 'UNUSED' ? { label: '미이용', tone: 'neutral' }
      : { label: '예약', tone: 'success' }

export type ViewFilter = 'ALL' | 'RESERVED' | 'IN_USE' | 'DONE'
export const VIEW_FILTERS: { value: ViewFilter; label: string }[] = [
  { value: 'ALL', label: '전체' },
  { value: 'RESERVED', label: '예약' },
  { value: 'IN_USE', label: '운행 중' },
  { value: 'DONE', label: '운행 완료' },
]
