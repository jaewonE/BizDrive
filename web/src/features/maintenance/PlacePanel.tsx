import { EMPTY, formatDateTime } from '../../lib/format'
import { PLACE_LABEL } from './labels'
import type { VehiclePlace } from './useFleetStatus'

const STEPS: VehiclePlace['state'][] = ['IDLE', 'RESERVED', 'IN_USE']

function detail(place: VehiclePlace): { lead: string; sub: string } {
  if (place.state === 'IN_USE') {
    const { trip } = place
    return {
      lead: `${trip.employee.department} ${trip.employee.name}`,
      sub: `${trip.origin ?? EMPTY} → ${trip.destination ?? EMPTY} · ${formatDateTime(trip.started_at)} 출발`,
    }
  }
  if (place.state === 'RESERVED') {
    const { reservation } = place
    return {
      lead: reservation.employee.name,
      sub: `${formatDateTime(reservation.starts_at)} ~ ${formatDateTime(reservation.ends_at)}`,
    }
  }
  return place.next
    ? { lead: '다음 예약', sub: `${place.next.employee.name} · ${formatDateTime(place.next.starts_at)}` }
    : { lead: '예정된 예약이 없습니다', sub: '' }
}

/** 지금 이 차가 어떤 상태인지. 현재 단계만 강조한다 */
export function PlacePanel({ place }: { place: VehiclePlace }) {
  const { lead, sub } = detail(place)
  return (
    <section className="glass flex flex-col gap-4 p-6">
      <div>
        <p className="text-control text-muted">현재 위치</p>
        <h2 className="text-h2 text-brand">{PLACE_LABEL[place.state].label}</h2>
        <p className="mt-1 text-label font-medium text-title">{lead}</p>
        {sub && <p className="text-control text-muted">{sub}</p>}
      </div>
      <ol className="flex flex-col gap-2">
        {STEPS.map((step) => {
          const current = step === place.state
          return (
            <li key={step} className={`flex items-center gap-3 text-label ${current ? 'font-semibold text-title' : 'text-muted'}`}>
              <span className={`size-2.5 rounded-full ${current ? 'bg-brand ring-4 ring-blue-200' : 'bg-blue-200'}`} />
              {PLACE_LABEL[step].label}
            </li>
          )
        })}
      </ol>
    </section>
  )
}
