import { useEffect, useRef } from 'react'
import { Empty } from '../../ui'
import { vehicleLabel, type Reservation, type VehicleRef } from './queries'
import { HOUR_PX, SLOT_MINUTES, minutesFrom, stamp, timeOf } from './time'

const HOURS = Array.from({ length: 24 }, (_, hour) => hour)
const SLOTS = Array.from({ length: (24 * 60) / SLOT_MINUTES }, (_, slot) => slot * SLOT_MINUTES)
const clock = (minutes: number) => `${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`
const SLOT_PX = (HOUR_PX * SLOT_MINUTES) / 60
const LABEL = 'sticky left-0 z-20 w-28 shrink-0 bg-soft px-3 py-2 sm:w-40'

/** 사원·관리자 화면이 함께 쓰는 하루 시간표. 빈 곳을 누르면 onEmpty, 예약을 누르면 onOpen. */
export function Timetable({ day, vehicles, reservations, meId, onEmpty, onOpen }: {
  day: string
  vehicles: VehicleRef[]
  reservations: Reservation[]
  meId: string
  onEmpty: (vehicle: VehicleRef, minutes: number) => void
  onOpen: (reservation: Reservation) => void
}) {
  const scroller = useRef<HTMLDivElement>(null)
  useEffect(() => { if (scroller.current) scroller.current.scrollLeft = 7 * HOUR_PX }, [day])

  if (vehicles.length === 0) return <Empty>등록된 법인차량이 없습니다</Empty>
  return (
    <div ref={scroller} className="overflow-x-auto">
      <div style={{ width: `max(100%, calc(10rem + ${24 * HOUR_PX}px))` }}>
        <div className="flex border-b border-blue-200 bg-row-head text-control font-semibold text-title">
          <div className={LABEL}>차량</div>
          <div className="flex">
            {HOURS.map((hour) => <div key={hour} style={{ width: HOUR_PX }} className="border-l border-blue-200 px-1 py-2 tabular-nums">{String(hour).padStart(2, '0')}</div>)}
          </div>
        </div>
        {vehicles.map((vehicle) => (
          <div key={vehicle.id} className="flex border-b border-blue-200 odd:bg-row-odd even:bg-row-even">
            <div className={LABEL}>
              <p className="text-control font-semibold text-title">{vehicle.model}</p>
              <p className="text-control text-muted">{vehicle.plate_no}</p>
            </div>
            <div className="relative h-14 shrink-0" style={{ width: 24 * HOUR_PX }}>
              {SLOTS.map((minutes) => (
                <button key={minutes} type="button" tabIndex={-1} aria-label={`${vehicleLabel(vehicle)} ${clock(minutes)} 예약`}
                  onClick={() => onEmpty(vehicle, minutes)} style={{ left: (minutes / SLOT_MINUTES) * SLOT_PX, width: SLOT_PX }}
                  className={`absolute inset-y-0 hover:bg-row-hover ${minutes % 60 === 0 ? 'border-l border-blue-200' : 'border-l border-blue-100'}`} />
              ))}
              {reservations.filter((r) => r.vehicle.id === vehicle.id).map((r) => {
                const start = Math.max(0, minutesFrom(day, r.starts_at))
                const end = Math.min(1440, minutesFrom(day, r.ends_at))
                if (end <= start) return null
                const mine = r.employee.id === meId
                return (
                  <button key={r.id} type="button" onClick={() => onOpen(r)} title={`${r.employee.name} ${stamp(r.starts_at)}~${stamp(r.ends_at)}`}
                    style={{ left: (start / 60) * HOUR_PX, width: ((end - start) / 60) * HOUR_PX }}
                    className={`absolute inset-y-1 z-10 overflow-hidden rounded-tab border px-2 text-left text-control ${mine ? 'border-brand bg-brand text-white hover:bg-brand-hover' : 'border-blue-300 bg-info-bg text-info-fg hover:bg-blue-200'}`}>
                    <span className="block truncate font-semibold">{r.employee.name}</span>
                    <span className="block truncate tabular-nums">{timeOf(r.starts_at)}~{timeOf(r.ends_at)}</span>
                  </button>
                )
              })}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
