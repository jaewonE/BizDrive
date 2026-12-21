import { useState } from 'react'
import { Badge, Button, ErrorNote, Field, Input, Loading, Panel, Select, Table } from '../../ui'
import { seoulDay, seoulIso } from '../../lib/format'
import { reservationState, vehicleLabel, useCorporateVehicles, useReservations, type Reservation } from './queries'
import { addDays, stamp } from './time'

/** 사원은 내 예약, 관리자는 차량별 현황. 표 안의 버튼은 행 클릭과 분리한다. */
export function ReservationList({ admin, meId, onOpen, onEdit }: {
  admin: boolean; meId: string; onOpen: (r: Reservation, cancel: boolean) => void; onEdit: (r: Reservation) => void
}) {
  const today = seoulDay()
  const [vehicleId, setVehicleId] = useState('')
  const [from, setFrom] = useState(today)
  const [to, setTo] = useState(addDays(today, admin ? 30 : 90))
  const vehicles = useCorporateVehicles()
  const query = useReservations({ from: seoulIso(from), to: seoulIso(addDays(to || from, 1)), vehicleId: vehicleId || undefined, mine: !admin })

  const filters = admin && (
    <div className="mb-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
      <Field label="차량">{(id) => (
        <Select id={id} value={vehicleId} onChange={(e) => setVehicleId(e.target.value)}>
          <option value="">전체 차량</option>
          {vehicles.data?.map((v) => <option key={v.id} value={v.id}>{vehicleLabel(v)}</option>)}
        </Select>
      )}</Field>
      <Field label="시작">{(id) => <Input id={id} type="date" value={from} onChange={(e) => setFrom(e.target.value)} />}</Field>
      <Field label="끝">{(id) => <Input id={id} type="date" min={from} value={to} onChange={(e) => setTo(e.target.value)} />}</Field>
    </div>
  )

  return (
    <Panel title={admin ? '차량별 예약 현황' : '내 예약'}>
      {filters}
      {query.isPending ? <Loading /> : query.isError ? <ErrorNote error={query.error} onRetry={() => void query.refetch()} /> : (
        <Table<Reservation> rows={query.data.filter((r) => r.status === 'CONFIRMED')} rowKey={(r) => r.id} empty={admin ? '이 기간의 예약이 없습니다' : '앞으로 예정된 내 예약이 없습니다'}
          onRowClick={(r) => onOpen(r, false)}
          columns={[
            { key: 'vehicle', header: '차량', render: (r) => <span className="whitespace-nowrap">{vehicleLabel(r.vehicle)}</span> },
            { key: 'who', header: '예약자', render: (r) => <span className="whitespace-nowrap">{r.employee.name}</span> },
            { key: 'start', header: '시작', render: (r) => <span className="whitespace-nowrap">{stamp(r.starts_at)}</span> },
            { key: 'end', header: '종료', render: (r) => <span className="whitespace-nowrap">{stamp(r.ends_at)}</span> },
            { key: 'purpose', header: '목적', render: (r) => r.purpose || '-' },
            { key: 'status', header: '상태', render: (r) => { const state = reservationState(r); return <Badge tone={state.tone}>{state.label}</Badge> } },
            { key: 'actions', header: '', render: (r) => (
              <div className="flex justify-end gap-2">
                {(admin || r.employee.id === meId) && <Button onClick={(e) => { e.stopPropagation(); onEdit(r) }}>변경</Button>}
                <Button variant="danger" onClick={(e) => { e.stopPropagation(); onOpen(r, true) }}>취소</Button>
              </div>
            ) },
          ]} />
      )}
    </Panel>
  )
}
