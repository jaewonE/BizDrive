import { useState } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { Button, ErrorNote, IconButton, Input, Loading, PageTitle, Panel } from '../../ui'
import { seoulDay } from '../../lib/format'
import { useSession } from '../../lib/session'
import { DetailModal } from './DetailModal'
import { Notice } from './Notice'
import { ReservationList } from './ReservationList'
import { ReserveModal, type FormStart } from './ReserveModal'
import { Timetable } from './Timetable'
import { useCorporateVehicles, useReservations, type Reservation } from './queries'
import { addDays, dayRange } from './time'

type Modal = { type: 'form'; start: FormStart } | { type: 'detail'; reservation: Reservation; cancel: boolean }

/** 사원과 관리자 예약 화면이 함께 쓴다. 역할은 세션에서 읽는다. */
export function ReservationWorkspace({ title }: { title: string }) {
  const session = useSession()
  const [day, setDay] = useState(seoulDay())
  const [modal, setModal] = useState<Modal | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const vehicles = useCorporateVehicles()
  const reservations = useReservations(dayRange(day))
  if (!session) return null
  const admin = session.role === 'ADMIN'
  const meId = session.employee.id

  const done = (text: string) => { setMessage(text); setModal(null) }
  const openForm = (start: FormStart) => { setMessage(null); setModal({ type: 'form', start }) }
  const firstVehicle = vehicles.data?.[0]

  const body = vehicles.isPending || reservations.isPending ? <Loading />
    : vehicles.isError ? <ErrorNote error={vehicles.error} onRetry={() => void vehicles.refetch()} />
    : reservations.isError ? <ErrorNote error={reservations.error} onRetry={() => void reservations.refetch()} />
    : (
      <Timetable day={day} vehicles={vehicles.data} reservations={reservations.data.filter((r) => r.status === 'CONFIRMED')} meId={meId}
        onEmpty={(vehicle, startMinutes) => openForm({ kind: 'create', vehicleId: vehicle.id, day, startMinutes })}
        onOpen={(reservation) => { setMessage(null); setModal({ type: 'detail', reservation, cancel: false }) }} />
    )

  return (
    <div className="flex flex-col gap-6">
      <PageTitle actions={firstVehicle && (
        <Button variant="primary" onClick={() => openForm({ kind: 'create', vehicleId: firstVehicle.id, day, startMinutes: 9 * 60 })}>예약하기</Button>
      )}>{title}</PageTitle>
      {message && <Notice tone="success">{message}</Notice>}
      <Panel title="차량별 시간표" actions={(
        <div className="flex items-center gap-2">
          <IconButton label="전날" onClick={() => setDay(addDays(day, -1))}><ChevronLeft size={20} /></IconButton>
          <Input type="date" aria-label="날짜" className="w-auto" value={day} onChange={(e) => e.target.value && setDay(e.target.value)} />
          <IconButton label="다음 날" onClick={() => setDay(addDays(day, 1))}><ChevronRight size={20} /></IconButton>
          <Button onClick={() => setDay(seoulDay())}>오늘</Button>
        </div>
      )}>{body}</Panel>
      <ReservationList admin={admin} meId={meId}
        onOpen={(reservation, cancel) => { setMessage(null); setModal({ type: 'detail', reservation, cancel }) }}
        onEdit={(reservation) => openForm({ kind: 'edit', reservation })} />
      {modal?.type === 'form' && vehicles.data && (
        <ReserveModal start={modal.start} vehicles={vehicles.data} onClose={() => setModal(null)} onDone={done} />
      )}
      {modal?.type === 'detail' && (
        <DetailModal reservation={modal.reservation} meId={meId} admin={admin} cancelFirst={modal.cancel}
          onClose={() => setModal(null)} onEdit={(reservation) => openForm({ kind: 'edit', reservation })} onDone={done} />
      )}
    </div>
  )
}
