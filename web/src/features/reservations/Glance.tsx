import { SquareArrowOutUpRight } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { useState } from 'react'
import { ErrorNote, IconButton, Loading, Panel, Tabs } from '../../ui'
import { seoulDay } from '../../lib/format'
import { useSession } from '../../lib/session'
import { Timetable, TimetableLegend } from './Timetable'
import { VIEW_FILTERS, useCorporateVehicles, useReservations, useVehicleTrips, type ViewFilter } from './queries'
import { dayRange } from './time'

/** 오늘 예약을 보기만 하는 작은 시간표. 예약과 변경은 예약 화면에서 한다. */
export function ReservationGlance() {
  const navigate = useNavigate()
  const session = useSession()
  const [view, setView] = useState<ViewFilter>('ALL')
  const day = seoulDay()
  const vehicles = useCorporateVehicles()
  const reservations = useReservations(dayRange(day))
  const trips = useVehicleTrips(dayRange(day))
  const error = vehicles.error ?? reservations.error

  return (
    <Panel title="오늘 차량 현황" className="relative">
      <div className="absolute right-3 top-3">
        <IconButton label="예약 화면" onClick={() => navigate('/admin/reservations')}><SquareArrowOutUpRight size={20} /></IconButton>
      </div>
      <div className="mb-4 flex flex-wrap items-center gap-3 pr-12">
        <Tabs label="보기" value={view} options={VIEW_FILTERS} onChange={setView} />
        <TimetableLegend />
      </div>
      {vehicles.isPending || reservations.isPending ? <Loading />
        : error ? <ErrorNote error={error} onRetry={() => { void vehicles.refetch(); void reservations.refetch() }} />
        : <Timetable compact view={view} day={day} vehicles={vehicles.data!} reservations={reservations.data!.filter((r) => r.status === 'CONFIRMED')} meId={session?.employee.id ?? ''} trips={trips.data ?? []}
          onOpenTrip={(t) => navigate(`/admin/trips/${t.id}`)}
          onOpen={(r) => navigate(`/admin/reservations?day=${day}&reservation=${r.id}`)} />}
    </Panel>
  )
}
