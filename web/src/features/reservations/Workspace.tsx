import { useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { Button, ErrorNote, IconButton, Input, Loading, Modal, PageTitle, Panel, Tabs } from '../../ui'
import { seoulDay } from '../../lib/format'
import { useSession } from '../../lib/session'
import { DetailModal } from './DetailModal'
import { Notice } from './Notice'
import { ReservationList } from './ReservationList'
import { ReserveModal, type FormStart } from './ReserveModal'
import { Timetable, TimetableLegend } from './Timetable'
import { VIEW_FILTERS, useCorporateVehicles, useReservations, useVehicleTrips, type Reservation, type VehicleTrip, type ViewFilter } from './queries'
import { addDays, dayRange, stamp } from './time'

type Modal = { type: 'form'; start: FormStart } | { type: 'detail'; reservation: Reservation; cancel: boolean }

/** 사원과 관리자 예약 화면이 함께 쓴다. 역할은 세션에서 읽는다. */
export function ReservationWorkspace({ title }: { title: string }) {
  const session = useSession()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [summary, setSummary] = useState<VehicleTrip | null>(null)
  const [day, setDay] = useState(() => params.get('day') || seoulDay())
  const highlightId = params.get('reservation')
  const [view, setView] = useState<ViewFilter>('ALL')
  const [modal, setModal] = useState<Modal | null>(null)
  const [message, setMessage] = useState<{ text: string; tone: 'success' | 'warning' } | null>(null)
  const vehicles = useCorporateVehicles()
  const reservations = useReservations(dayRange(day))
  const trips = useVehicleTrips(dayRange(day))
  if (!session) return null
  const admin = session.role === 'ADMIN'
  const meId = session.employee.id

  const done = (text: string, tone: 'success' | 'warning' = 'success') => { setMessage({ text, tone }); setModal(null) }
  const openForm = (start: FormStart) => { setMessage(null); setModal({ type: 'form', start }) }
  const firstVehicle = vehicles.data?.[0]

  const body = vehicles.isPending || reservations.isPending ? <Loading />
    : vehicles.isError ? <ErrorNote error={vehicles.error} onRetry={() => void vehicles.refetch()} />
    : reservations.isError ? <ErrorNote error={reservations.error} onRetry={() => void reservations.refetch()} />
    : (
      <Timetable day={day} vehicles={vehicles.data} reservations={reservations.data.filter((r) => r.status === 'CONFIRMED')} meId={meId} view={view} highlightId={highlightId} trips={trips.data ?? []}
        onOpenTrip={(trip) => (admin ? navigate(`/admin/trips/${trip.id}`) : setSummary(trip))}
        onEmpty={(vehicle, startMinutes) => openForm({ kind: 'create', vehicleId: vehicle.id, day, startMinutes })}
        onOpen={(reservation) => { setMessage(null); setModal({ type: 'detail', reservation, cancel: false }) }} />
    )

  return (
    <>
      <PageTitle actions={firstVehicle && (
        <Button variant="primary" onClick={() => openForm({ kind: 'create', vehicleId: firstVehicle.id, day, startMinutes: 9 * 60 })}>예약하기</Button>
      )}>{title}</PageTitle>
      <div className="flex flex-col gap-6">
        {message && <Notice tone={message.tone}>{message.text}</Notice>}
        <Panel title="차량별 시간표" actions={(
          <div className="flex items-center gap-2">
            <IconButton label="전날" onClick={() => setDay(addDays(day, -1))}><ChevronLeft size={20} /></IconButton>
            <Input type="date" aria-label="날짜" className="w-auto" value={day} onChange={(e) => e.target.value && setDay(e.target.value)} />
            <IconButton label="다음 날" onClick={() => setDay(addDays(day, 1))}><ChevronRight size={20} /></IconButton>
            <Button onClick={() => setDay(seoulDay())}>오늘</Button>
          </div>
        )}>
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <Tabs label="보기" value={view} options={VIEW_FILTERS} onChange={setView} />
            <TimetableLegend />
          </div>
          {body}
        </Panel>
        <ReservationList admin={admin} meId={meId}
          onOpen={(reservation, cancel) => { setMessage(null); setModal({ type: 'detail', reservation, cancel }) }}
          onEdit={(reservation) => openForm({ kind: 'edit', reservation })} />
        {summary && (
          <Modal title={summary.status === 'IN_PROGRESS' ? '운행 중' : '운행 완료'} onClose={() => setSummary(null)} footer={<Button onClick={() => setSummary(null)}>닫기</Button>}>
            <dl className="grid grid-cols-[5rem_1fr] gap-x-3 gap-y-2 text-label">
              <dt className="text-muted">운전자</dt><dd className="text-body">{summary.employee.department} {summary.employee.name}</dd>
              <dt className="text-muted">출발</dt><dd className="text-body">{stamp(summary.started_at)}</dd>
              <dt className="text-muted">도착</dt><dd className="text-body">{summary.ended_at ? stamp(summary.ended_at) : '운행 중'}</dd>
            </dl>
          </Modal>
        )}
        {modal?.type === 'form' && vehicles.data && (
          <ReserveModal start={modal.start} vehicles={vehicles.data} admin={admin} meId={meId} onClose={() => setModal(null)} onDone={done} />
        )}
        {modal?.type === 'detail' && (
          <DetailModal reservation={modal.reservation} meId={meId} admin={admin} cancelFirst={modal.cancel}
            onClose={() => setModal(null)} onEdit={(reservation) => openForm({ kind: 'edit', reservation })} onDone={done} />
        )}
      </div>
    </>
  )
}
