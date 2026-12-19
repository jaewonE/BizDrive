import { useQuery } from '@tanstack/react-query'
import { ApiError, api, unwrap, type Schemas } from '../../api/client'
import { seoulIso } from '../../lib/format'
import { addDays, dayOf } from './time'

export type Reservation = Schemas['Reservation']
export type VehicleRef = Schemas['VehicleRef']

export const RESERVATIONS = ['reservations'] as const

export const useCorporateVehicles = () =>
  useQuery({
    queryKey: ['vehicles', 'corporate'],
    queryFn: () => unwrap(api.GET('/v1/vehicles', { params: { query: { kind: 'CORPORATE' } } })),
  })

export type ListParams = { from: string; to: string; vehicleId?: string; mine?: boolean }

export const useReservations = (params: ListParams) =>
  useQuery({
    queryKey: [...RESERVATIONS, params],
    queryFn: () =>
      unwrap(api.GET('/v1/reservations', {
        params: { query: { from: params.from, to: params.to, vehicle_id: params.vehicleId, mine: params.mine || undefined } },
      })),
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
