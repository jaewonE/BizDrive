import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api, unwrap } from '../../api/client'
import { Button, Field, Input, Modal, Select } from '../../ui'
import { EmployeePick } from './EmployeePick'
import { Notice } from './Notice'
import { RESERVATIONS, fetchLatest, inUseLabel, isInUse, isVersionConflict, overlapOf, vehicleLabel, type Overlap, type Reservation, type VehicleWithUsage } from './queries'
import { dayOf, isoAt, stamp, timeOf } from './time'

export type FormStart =
  | { kind: 'create'; vehicleId: string; day: string; startMinutes: number }
  | { kind: 'edit'; reservation: Reservation }

type Fields = { employeeId: string; vehicleId: string; startDay: string; startTime: string; endDay: string; endTime: string; purpose: string }

const clock = (minutes: number) => `${String(Math.floor(minutes / 60) % 24).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`

function initial(start: FormStart, meId: string): Fields {
  if (start.kind === 'edit') {
    const r = start.reservation
    return { employeeId: r.employee.id, vehicleId: r.vehicle.id, startDay: dayOf(r.starts_at), startTime: timeOf(r.starts_at), endDay: dayOf(r.ends_at), endTime: timeOf(r.ends_at), purpose: r.purpose ?? '' }
  }
  const end = start.startMinutes + 60
  const endDay = isoAt(start.day, end).slice(0, 10)
  return { employeeId: meId, vehicleId: start.vehicleId, startDay: start.day, startTime: clock(start.startMinutes), endDay, endTime: clock(end), purpose: '' }
}

const toMinutes = (time: string) => Number(time.slice(0, 2)) * 60 + Number(time.slice(3, 5))

export function ReserveModal({ start, vehicles, admin, meId, onClose, onDone }: {
  start: FormStart; vehicles: VehicleWithUsage[]; admin: boolean; meId: string; onClose: () => void; onDone: (message: string, tone?: 'success' | 'warning') => void
}) {
  const queryClient = useQueryClient()
  const [base, setBase] = useState(start.kind === 'edit' ? start.reservation : null)
  const [fields, setFields] = useState(() => initial(start, meId))
  const [overlap, setOverlap] = useState<Overlap | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const set = (patch: Partial<Fields>) => setFields((current) => ({ ...current, ...patch }))

  const save = useMutation({
    mutationFn: (vehicleId: string) => {
      const body = {
        vehicle_id: vehicleId,
        ...(admin ? { employee_id: fields.employeeId } : {}),
        starts_at: isoAt(fields.startDay, toMinutes(fields.startTime)),
        ends_at: isoAt(fields.endDay, toMinutes(fields.endTime)),
        purpose: fields.purpose.trim() || null,
      }
      return base
        ? unwrap(api.PATCH('/v1/reservations/{reservation_id}', { params: { path: { reservation_id: base.id } }, body: { ...body, version: base.version } }))
        : unwrap(api.POST('/v1/reservations', { body }))
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: RESERVATIONS })
      onDone(base ? '예약을 변경했습니다' : '예약했습니다')
    },
    onError: async (e) => {
      setNotice(null)
      if (isInUse(e)) {
        // 운행이 먼저 시작됐다. 모달을 닫고 시간표로 돌아가 차량 상태를 다시 받는다
        void queryClient.invalidateQueries({ queryKey: ['vehicles'] })
        void queryClient.invalidateQueries({ queryKey: RESERVATIONS })
        onDone(e.message, 'warning')
        return
      }
      setOverlap(overlapOf(e))
      if (overlapOf(e)) { setError(null); return }
      setError(e instanceof Error ? e.message : '요청을 처리하지 못했습니다')
      if (base && isVersionConflict(e)) {
        void queryClient.invalidateQueries({ queryKey: RESERVATIONS })
        const latest = await fetchLatest(base).catch(() => null)
        if (!latest || latest.status === 'CANCELLED') { onDone('예약이 바뀌었거나 취소되어 목록을 다시 불러왔습니다'); return }
        setBase(latest)
        setFields(initial({ kind: 'edit', reservation: latest }, meId))
        setNotice('최신 내용을 다시 불러왔습니다. 확인하고 다시 저장하세요')
      }
    },
  })

  const selectedBusy = vehicles.some((v) => v.id === fields.vehicleId && v.usage?.state === 'IN_USE')

  const submit = (vehicleId = fields.vehicleId) => {
    setOverlap(null); setError(null)
    if (!fields.startDay || !fields.startTime || !fields.endDay || !fields.endTime) { setError('날짜와 시간을 모두 입력하세요'); return }
    if (isoAt(fields.endDay, toMinutes(fields.endTime)) <= isoAt(fields.startDay, toMinutes(fields.startTime))) { setError('종료가 시작보다 늦어야 합니다'); return }
    set({ vehicleId })
    save.mutate(vehicleId)
  }

  return (
    <Modal title={base ? '예약 변경' : '차량 예약'} onClose={onClose}
      footer={<>
        <Button onClick={onClose}>닫기</Button>
        <Button variant="primary" disabled={save.isPending || selectedBusy} onClick={() => submit()}>{save.isPending ? '저장 중' : base ? '변경' : '예약'}</Button>
      </>}>
      <form className="flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); submit() }}>
        {notice && <Notice tone="warning">{notice}</Notice>}
        {selectedBusy && <Notice tone="warning">{inUseLabel(vehicles.find((v) => v.id === fields.vehicleId)?.usage)}. 운행 중인 차량은 예약할 수 없습니다</Notice>}
        {admin && <EmployeePick value={fields.employeeId} onChange={(employeeId) => set({ employeeId })} />}
        <Field label="차량">{(id) => (
          <Select id={id} value={fields.vehicleId} onChange={(e) => set({ vehicleId: e.target.value })}>
            {vehicles.map((v) => <option key={v.id} value={v.id} disabled={v.usage?.state === 'IN_USE'}>{vehicleLabel(v)}{v.usage?.state === 'IN_USE' ? ` (${inUseLabel(v.usage)})` : ''}</option>)}
          </Select>
        )}</Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="시작 날짜">{(id) => <Input id={id} type="date" value={fields.startDay} onChange={(e) => set({ startDay: e.target.value, endDay: fields.endDay < e.target.value ? e.target.value : fields.endDay })} />}</Field>
          <Field label="시작 시간">{(id) => <Input id={id} type="time" step={1800} value={fields.startTime} onChange={(e) => set({ startTime: e.target.value })} />}</Field>
          <Field label="종료 날짜">{(id) => <Input id={id} type="date" min={fields.startDay} value={fields.endDay} onChange={(e) => set({ endDay: e.target.value })} />}</Field>
          <Field label="종료 시간">{(id) => <Input id={id} type="time" step={1800} value={fields.endTime} onChange={(e) => set({ endTime: e.target.value })} />}</Field>
        </div>
        <Field label="목적">{(id) => <Input id={id} value={fields.purpose} maxLength={100} onChange={(e) => set({ purpose: e.target.value })} />}</Field>
        {error && <p role="alert" className="rounded-control bg-danger-bg px-4 py-3 text-control text-danger-fg">{error}</p>}
        {overlap && (
          <div role="alert" className="flex flex-col gap-3 rounded-control bg-danger-bg px-4 py-3 text-control text-danger-fg">
            <p className="font-semibold">{overlap.message}</p>
            <ul className="flex flex-col gap-1">
              {overlap.conflicts.map((c) => <li key={c.id} className="tabular-nums">{c.employee.name} · {stamp(c.starts_at)}~{stamp(c.ends_at)}</li>)}
            </ul>
            {overlap.available.length > 0 ? (
              <div className="flex flex-col gap-2">
                <p className="font-semibold">같은 시간에 비어 있는 차량 (누르면 바로 예약)</p>
                <div className="flex flex-wrap gap-2">
                  {overlap.available.map((v) => <Button key={v.id} variant="primary" disabled={save.isPending} onClick={() => submit(v.id)}>{vehicleLabel(v)}</Button>)}
                </div>
              </div>
            ) : <p>같은 시간에 비어 있는 차량이 없습니다</p>}
          </div>
        )}
        <button type="submit" className="hidden" aria-hidden tabIndex={-1} />
      </form>
    </Modal>
  )
}
