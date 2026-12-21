import { useQuery } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from '../../api/client'
import { LIVE } from '../reservations/queries'

type Trip = Schemas['Trip']
type Reservation = Schemas['Reservation']

export type VehiclePlace =
  | { state: 'IN_USE'; trip: Trip }
  | { state: 'RESERVED'; reservation: Reservation }
  | { state: 'IDLE'; next: Reservation | null }

/** GPS가 없어서 위치는 운행 중인 기록과 예약으로 알린다. 운행 중 > 지금 예약 > 대기 순이다 */
export function useFleetStatus() {
  const trips = useQuery({
    queryKey: ['fleet-status', 'trips'],
    queryFn: () => unwrap(api.GET('/v1/trips', { params: { query: { status: 'IN_PROGRESS', vehicle_kind: 'CORPORATE', page_size: 100 } } })),
    ...LIVE,
  })
  const reservations = useQuery({
    queryKey: ['fleet-status', 'reservations'],
    queryFn: () => {
      const now = new Date()
      const to = new Date(now.getTime() + 14 * 24 * 60 * 60 * 1000)
      return unwrap(api.GET('/v1/reservations', { params: { query: { from: now.toISOString(), to: to.toISOString() } } }))
    },
    ...LIVE,
  })

  const vehicles = useQuery({
    queryKey: ['fleet-status', 'vehicles'],
    queryFn: () => unwrap(api.GET('/v1/vehicles', { params: { query: { kind: 'CORPORATE' } } })),
    ...LIVE,
  })

  const placeOf = (vehicleId: string): VehiclePlace => {
    // 상태 판단은 서버(live_state) 한 곳에서 한다. 여기서는 그 상태에 맞는 운행·예약 내용만 붙인다.
    const live = vehicles.data?.find((v) => v.id === vehicleId)?.live_state
    const now = Date.now()
    const mine = (reservations.data ?? [])
      .filter((r) => r.vehicle.id === vehicleId)
      .sort((a, b) => a.starts_at.localeCompare(b.starts_at))
    const trip = trips.data?.items.find((t) => t.vehicle.id === vehicleId)
    if (live === 'IN_USE' && trip) return { state: 'IN_USE', trip }
    const current = mine.find((r) => new Date(r.starts_at).getTime() <= now && now < new Date(r.ends_at).getTime())
    if (live === 'RESERVED' && current) return { state: 'RESERVED', reservation: current }
    return { state: 'IDLE', next: mine.find((r) => new Date(r.starts_at).getTime() > now) ?? null }
  }

  return { placeOf, isPending: trips.isPending || reservations.isPending || vehicles.isPending, isError: trips.isError || reservations.isError || vehicles.isError }
}
