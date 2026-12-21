import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState, type FormEvent } from 'react'
import { api, ApiError, unwrap, type Schemas } from '../../api/client'
import { EMPTY, formatDate, formatKm, seoulDay } from '../../lib/format'
import { Button, ErrorNote, Field, Input, Loading, Modal, Table, type Column } from '../../ui'
import { MAINTENANCE_KIND_LABEL } from '../admin/shared'

type MaintenanceItem = Schemas['MaintenanceStatus']
type MaintenanceRecord = Schemas['MaintenanceRecord']

export function IntervalModal({ item, onClose, onSaved }: { item: MaintenanceItem; onClose: () => void; onSaved: () => void }) {
  const queryClient = useQueryClient()
  const [intervalKm, setIntervalKm] = useState(item.interval_km != null ? String(item.interval_km) : '')
  const [error, setError] = useState<string | null>(null)

  const mutation = useMutation({
    mutationFn: (value: number) =>
      unwrap(
        api.PUT('/v1/admin/maintenance/{vehicle_id}/{kind}', {
          params: { path: { vehicle_id: item.vehicle.id, kind: item.kind } },
          body: { interval_km: value },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['maintenance'] })
      onSaved()
    },
    onError: (err) => {
      if (err instanceof ApiError && err.code === 'VERSION_CONFLICT') {
        queryClient.invalidateQueries({ queryKey: ['maintenance'] })
      }
    },
  })

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault()
    const num = Number(intervalKm)
    if (!Number.isInteger(num) || num < 1) {
      setError('1 이상의 정수 km를 입력하세요')
      return
    }
    setError(null)
    mutation.mutate(num)
  }

  return (
    <Modal
      title={`${item.vehicle.plate_no} · ${MAINTENANCE_KIND_LABEL[item.kind]} 주기 설정`}
      onClose={() => {
        if (!mutation.isPending) onClose()
      }}
      footer={
        <>
          <Button disabled={mutation.isPending} onClick={onClose}>
            취소
          </Button>
          <Button type="submit" form="interval-form" variant="primary" disabled={mutation.isPending}>
            {mutation.isPending ? '저장 중...' : '저장'}
          </Button>
        </>
      }
    >
      <form id="interval-form" onSubmit={handleSubmit} className="flex flex-col gap-4">
        <Field label="교체 주기 (km)" error={error ?? undefined}>
          {(id) => (
            <Input
              id={id}
              type="number"
              min={1}
              step={1}
              inputMode="numeric"
              value={intervalKm}
              placeholder="예: 10000"
              onChange={(e) => setIntervalKm(e.target.value)}
            />
          )}
        </Field>
        {mutation.isError && <ErrorNote error={mutation.error} />}
      </form>
    </Modal>
  )
}

export function AddRecordModal({ item, onClose, onSaved }: { item: MaintenanceItem; onClose: () => void; onSaved: () => void }) {
  const queryClient = useQueryClient()
  const odoInputRef = useRef<HTMLInputElement>(null)
  const [replacedOn, setReplacedOn] = useState(seoulDay())
  const [odometerKm, setOdometerKm] = useState('')
  const [note, setNote] = useState('')
  const [odoRequired, setOdoRequired] = useState(false)
  const [validationError, setValidationError] = useState<string | null>(null)

  const mutation = useMutation({
    mutationFn: (body: { replaced_on: string; odometer_km: number | null; note: string | null }) =>
      unwrap(
        api.POST('/v1/admin/maintenance/{vehicle_id}/{kind}/records', {
          params: { path: { vehicle_id: item.vehicle.id, kind: item.kind } },
          body,
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['maintenance'] })
      queryClient.invalidateQueries({ queryKey: ['maintenance-records', item.vehicle.id, item.kind] })
      onSaved()
    },
    onError: (err) => {
      if (err instanceof ApiError && err.code === 'ODOMETER_REQUIRED') {
        setOdoRequired(true)
        setTimeout(() => odoInputRef.current?.focus(), 0)
      }
      if (err instanceof ApiError && err.code === 'VERSION_CONFLICT') {
        queryClient.invalidateQueries({ queryKey: ['maintenance'] })
      }
    },
  })

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault()
    if (!replacedOn) {
      setValidationError('교체 날짜를 입력하세요')
      return
    }
    const trimmedOdo = odometerKm.trim()
    if (odoRequired && !trimmedOdo) {
      setValidationError('교체 시점 ODO를 입력하세요')
      odoInputRef.current?.focus()
      return
    }
    let parsedOdo: number | null = null
    if (trimmedOdo) {
      const num = Number(trimmedOdo)
      if (!Number.isInteger(num) || num < 0) {
        setValidationError('0 이상의 정수 km를 입력하세요')
        return
      }
      parsedOdo = num
    }
    setValidationError(null)
    mutation.mutate({
      replaced_on: replacedOn,
      odometer_km: parsedOdo,
      note: note.trim() || null,
    })
  }

  return (
    <Modal
      title={`${item.vehicle.plate_no} · ${MAINTENANCE_KIND_LABEL[item.kind]} 교체 등록`}
      onClose={() => {
        if (!mutation.isPending) onClose()
      }}
      footer={
        <>
          <Button disabled={mutation.isPending} onClick={onClose}>
            취소
          </Button>
          <Button type="submit" form="record-form" variant="primary" disabled={mutation.isPending}>
            {mutation.isPending ? '저장 중...' : '등록'}
          </Button>
        </>
      }
    >
      <form id="record-form" onSubmit={handleSubmit} className="flex flex-col gap-4">
        <Field label="교체 날짜">
          {(id) => <Input id={id} type="date" value={replacedOn} onChange={(e) => setReplacedOn(e.target.value)} />}
        </Field>
        <Field
          label={odoRequired ? '교체 시점 ODO (필수)' : '교체 시점 ODO (선택)'}
          error={validationError ?? undefined}
        >
          {(id) => (
            <input
              ref={odoInputRef}
              id={id}
              type="number"
              min={0}
              step={1}
              inputMode="numeric"
              aria-invalid={odoRequired && !odometerKm.trim()}
              value={odometerKm}
              placeholder="비우면 해당 날짜 이전 마지막 ODO 사용"
              onChange={(e) => {
                setOdometerKm(e.target.value)
                if (validationError) setValidationError(null)
              }}
              className="h-10 w-full rounded-control border border-[rgba(163,196,239,0.53)] bg-white/70 px-3 text-control text-body placeholder:text-muted focus:border-accent disabled:bg-blue-100 disabled:text-muted aria-invalid:border-danger"
            />
          )}
        </Field>
        <Field label="메모 (선택)">
          {(id) => <Input id={id} value={note} placeholder="정비소, 특이사항 등" onChange={(e) => setNote(e.target.value)} />}
        </Field>
        {mutation.isError && <ErrorNote error={mutation.error} />}
      </form>
    </Modal>
  )
}

export function HistoryModal({ item, onClose }: { item: MaintenanceItem; onClose: () => void }) {
  const recordsQuery = useQuery({
    queryKey: ['maintenance-records', item.vehicle.id, item.kind],
    queryFn: () =>
      unwrap(
        api.GET('/v1/admin/maintenance/{vehicle_id}/{kind}/records', {
          params: { path: { vehicle_id: item.vehicle.id, kind: item.kind } },
        }),
      ),
  })

  const columns: Column<MaintenanceRecord>[] = [
    { key: 'replaced_on', header: '교체 날짜', render: (row) => formatDate(row.replaced_on) },
    { key: 'odometer_km', header: 'ODO', align: 'right', render: (row) => formatKm(row.odometer_km) },
    { key: 'note', header: '메모', render: (row) => row.note || EMPTY },
  ]

  return (
    <Modal
      wide
      title={`${item.vehicle.plate_no} · ${MAINTENANCE_KIND_LABEL[item.kind]} 교체 이력`}
      onClose={onClose}
      footer={<Button onClick={onClose}>닫기</Button>}
    >
      {recordsQuery.isLoading && <Loading />}
      {recordsQuery.isError && <ErrorNote error={recordsQuery.error} onRetry={() => recordsQuery.refetch()} />}
      {recordsQuery.data && (
        <Table columns={columns} rows={recordsQuery.data} rowKey={(row) => row.id} empty="등록된 교체 이력이 없습니다" />
      )}
    </Modal>
  )
}
