import { useState } from 'react'
import { downloadXlsx } from '../../api/client'
import type { Schemas } from '../../api/client'
import { seoulDay } from '../../lib/format'
import { Button, ErrorNote, Field, Input, Modal, Select } from '../../ui'
import { useEmployees, useVehicles } from './queries'

type Props = {
  kind: Schemas['VehicleKind']
  initial: { vehicleId: string; employeeId: string; from: string; to: string }
  onClose: () => void
  onDone: (result: { blankDistanceCount: number; filename: string }) => void
}

export function ExportDialog({ kind, initial, onClose, onDone }: Props) {
  const vehicles = useVehicles('CORPORATE')
  const employees = useEmployees()
  const [vehicleId, setVehicleId] = useState(initial.vehicleId)
  const [employeeId, setEmployeeId] = useState(initial.employeeId)
  const [from, setFrom] = useState(initial.from)
  const [to, setTo] = useState(initial.to)
  const [month, setMonth] = useState((initial.from || seoulDay()).slice(0, 7))
  const [confirmedOnly, setConfirmedOnly] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [touched, setTouched] = useState(false)

  const corporate = kind === 'CORPORATE'
  const missing = corporate ? !vehicleId || !from || !to || from > to : !employeeId || !month
  const plate = vehicles.data?.find((v) => v.id === vehicleId)?.plate_no
  const person = employees.data?.find((e) => e.id === employeeId)?.name

  async function run() {
    setTouched(true)
    if (missing) return
    setBusy(true)
    setError(null)
    try {
      const filename = corporate ? `운행기록부_${plate ?? ''}_${from}_${to}.xlsx` : `경비정산서_${person ?? ''}_${month}.xlsx`
      const query: Record<string, string> = corporate ? { vehicle_id: vehicleId, from, to } : { employee_id: employeeId, month }
      if (confirmedOnly) query.confirmed_only = 'true'
      const result = await downloadXlsx(corporate ? '/v1/exports/corporate-log' : '/v1/exports/personal-expense', query, filename)
      onDone({ ...result, filename })
    } catch (e) {
      setError(e)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal title={corporate ? '운행기록부 내려받기' : '경비 정산서 내려받기'} onClose={onClose}
      footer={<><Button onClick={onClose}>닫기</Button><Button variant="primary" onClick={run} disabled={busy}>{busy ? '만드는 중' : '내려받기'}</Button></>}>
      <div className="flex flex-col gap-4">
        {corporate ? (
          <>
            <Field label="차량" error={touched && !vehicleId ? '차량을 고르세요' : undefined}>
              {(id) => (
                <Select id={id} value={vehicleId} aria-invalid={touched && !vehicleId} onChange={(e) => setVehicleId(e.target.value)}>
                  <option value="">차량 선택</option>
                  {vehicles.data?.map((v) => <option key={v.id} value={v.id}>{v.plate_no} {v.model}</option>)}
                </Select>
              )}
            </Field>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Field label="시작일" error={touched && !from ? '기간을 정하세요' : undefined}>{(id) => <Input id={id} type="date" value={from} max={to || undefined} aria-invalid={touched && !from} onChange={(e) => setFrom(e.target.value)} />}</Field>
              <Field label="종료일" error={!touched ? undefined : !to ? '기간을 정하세요' : from > to ? '종료일이 시작일보다 빠릅니다' : undefined}>{(id) => <Input id={id} type="date" value={to} min={from || undefined} aria-invalid={touched && !to} onChange={(e) => setTo(e.target.value)} />}</Field>
            </div>
          </>
        ) : (
          <>
            <Field label="사용자" error={touched && !employeeId ? '사용자를 고르세요' : undefined}>
              {(id) => (
                <Select id={id} value={employeeId} aria-invalid={touched && !employeeId} onChange={(e) => setEmployeeId(e.target.value)}>
                  <option value="">사용자 선택</option>
                  {employees.data?.map((e) => <option key={e.id} value={e.id}>{e.name} ({e.department})</option>)}
                </Select>
              )}
            </Field>
            <Field label="월" error={touched && !month ? '월을 고르세요' : undefined}>{(id) => <Input id={id} type="month" value={month} aria-invalid={touched && !month} onChange={(e) => setMonth(e.target.value)} />}</Field>
          </>
        )}
        <label className="flex items-center gap-2 text-control text-title">
          <input type="checkbox" checked={confirmedOnly} onChange={(e) => setConfirmedOnly(e.target.checked)} className="size-4 accent-brand" />
          확인된 기록만 넣기
        </label>
        {error != null && <ErrorNote error={error} />}
      </div>
    </Modal>
  )
}
