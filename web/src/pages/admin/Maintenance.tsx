import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo, useRef, useState, type FormEvent } from 'react'
import { api, ApiError, unwrap, type Schemas } from '../../api/client'
import { MAINTENANCE_KIND_LABEL, MAINTENANCE_STATE } from '../../features/admin/shared'
import { EMPTY, formatDate, formatKm, seoulDay } from '../../lib/format'
import { Badge, Button, ErrorNote, Field, Input, Loading, Modal, PageTitle, Panel, Table, type Column } from '../../ui'

type MaintenanceItem = Schemas['MaintenanceStatus']
type MaintenanceRecord = Schemas['MaintenanceRecord']

const itemKey = (item: MaintenanceItem) => `${item.vehicle.id}:${item.kind}`

export default function Maintenance() {
  const [intervalTarget, setIntervalTarget] = useState<MaintenanceItem | null>(null)
  const [recordTarget, setRecordTarget] = useState<MaintenanceItem | null>(null)
  const [historyTarget, setHistoryTarget] = useState<MaintenanceItem | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const query = useQuery({
    queryKey: ['maintenance'],
    queryFn: () => unwrap(api.GET('/v1/admin/maintenance')),
  })

  const sortedRows = useMemo(() => {
    if (!query.data) return []
    return [...query.data].sort((a, b) => {
      const orderDiff = MAINTENANCE_STATE[a.state].order - MAINTENANCE_STATE[b.state].order
      if (orderDiff !== 0) return orderDiff
      const plateDiff = a.vehicle.plate_no.localeCompare(b.vehicle.plate_no, 'ko')
      if (plateDiff !== 0) return plateDiff
      return a.kind.localeCompare(b.kind)
    })
  }, [query.data])

  const counts = useMemo(() => {
    const result = { OVERDUE: 0, DUE_SOON: 0, NOT_SET: 0 }
    for (const row of sortedRows) {
      if (row.state === 'OVERDUE') result.OVERDUE += 1
      else if (row.state === 'DUE_SOON') result.DUE_SOON += 1
      else if (row.state === 'NOT_SET') result.NOT_SET += 1
    }
    return result
  }, [sortedRows])

  const columns: Column<MaintenanceItem>[] = [
    {
      key: 'vehicle',
      header: '차량',
      render: (row) => (
        <div className="flex flex-col whitespace-nowrap">
          <span className="font-semibold text-title">{row.vehicle.plate_no}</span>
          <span className="text-control text-muted">{row.vehicle.model}</span>
        </div>
      ),
    },
    {
      key: 'kind',
      header: '항목',
      render: (row) => <span className="whitespace-nowrap">{MAINTENANCE_KIND_LABEL[row.kind]}</span>,
    },
    {
      key: 'progress',
      header: '경과 / 주기',
      render: (row) => {
        if (row.interval_km == null) {
          return <span className="text-control text-muted">주기 미설정</span>
        }
        const elapsed = row.elapsed_km ?? 0
        const ratio = Math.min(100, Math.max(0, Math.round((elapsed / row.interval_km) * 100)))
        const barColor =
          row.state === 'OVERDUE' ? 'bg-danger' : row.state === 'DUE_SOON' ? 'bg-warning-fg' : 'bg-brand'
        return (
          <div className="min-w-[160px]">
            <div className="mb-1 flex items-center justify-between gap-2 text-control">
              <span className="text-body">
                {row.elapsed_km == null ? EMPTY : formatKm(row.elapsed_km)} / {formatKm(row.interval_km)}
              </span>
              <span className="text-muted">{row.elapsed_km == null ? EMPTY : `${Math.round((elapsed / row.interval_km) * 100)}%`}</span>
            </div>
            <div className="h-2 w-full overflow-hidden rounded-pill bg-blue-100">
              <div className={`h-full rounded-pill ${barColor}`} style={{ width: `${row.elapsed_km == null ? 0 : ratio}%` }} />
            </div>
          </div>
        )
      },
    },
    {
      key: 'last',
      header: '최근 교체',
      render: (row) => (
        <div className="flex flex-col">
          <span>{formatDate(row.last_replaced_on)}</span>
          <span className="text-control text-muted">{formatKm(row.last_odometer_km)}</span>
        </div>
      ),
    },
    {
      key: 'state',
      header: '상태',
      render: (row) => {
        const info = MAINTENANCE_STATE[row.state]
        return <Badge tone={info.tone}>{info.label}</Badge>
      },
    },
    {
      key: 'actions',
      header: '관리',
      align: 'right',
      render: (row) => (
        <div className="inline-flex justify-end gap-2">
          <Button
            onClick={(e) => {
              e.stopPropagation()
              setNotice(null)
              setIntervalTarget(row)
            }}
          >
            주기 설정
          </Button>
          <Button
            variant="primary"
            onClick={(e) => {
              e.stopPropagation()
              setNotice(null)
              setRecordTarget(row)
            }}
          >
            교체 등록
          </Button>
          <Button
            onClick={(e) => {
              e.stopPropagation()
              setHistoryTarget(row)
            }}
          >
            이력
          </Button>
        </div>
      ),
    },
  ]

  return (
    <div>
      <PageTitle
        actions={
          sortedRows.length > 0 && (
            <div className="flex flex-wrap gap-2">
              <Badge tone="danger">초과 {counts.OVERDUE}</Badge>
              <Badge tone="warning">임박 {counts.DUE_SOON}</Badge>
              <Badge tone="neutral">미설정 {counts.NOT_SET}</Badge>
            </div>
          )
        }
      >
        정비
      </PageTitle>

      {notice && (
        <div role="status" className="mb-4 flex items-center justify-between gap-3 rounded-control bg-success-bg px-4 py-3 text-control font-medium text-success-fg">
          <span>{notice}</span>
          <Button onClick={() => setNotice(null)}>닫기</Button>
        </div>
      )}

      <Panel title="법인차량 정비 현황">
        {query.isLoading && <Loading />}
        {query.isError && <ErrorNote error={query.error} onRetry={() => query.refetch()} />}
        {query.data && (
          <Table
            columns={columns}
            rows={sortedRows}
            rowKey={itemKey}
            empty="등록된 법인차량이 없습니다"
          />
        )}
      </Panel>

      {intervalTarget && (
        <IntervalModal
          item={intervalTarget}
          onClose={() => setIntervalTarget(null)}
          onSaved={() => {
            setIntervalTarget(null)
            setNotice(`${intervalTarget.vehicle.plate_no} ${MAINTENANCE_KIND_LABEL[intervalTarget.kind]} 주기를 저장했습니다`)
          }}
        />
      )}

      {recordTarget && (
        <AddRecordModal
          item={recordTarget}
          onClose={() => setRecordTarget(null)}
          onSaved={() => {
            setRecordTarget(null)
            setNotice(`${recordTarget.vehicle.plate_no} ${MAINTENANCE_KIND_LABEL[recordTarget.kind]} 교체를 등록했습니다`)
          }}
        />
      )}

      {historyTarget && <HistoryModal item={historyTarget} onClose={() => setHistoryTarget(null)} />}
    </div>
  )
}

function IntervalModal({ item, onClose, onSaved }: { item: MaintenanceItem; onClose: () => void; onSaved: () => void }) {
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

function AddRecordModal({ item, onClose, onSaved }: { item: MaintenanceItem; onClose: () => void; onSaved: () => void }) {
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

function HistoryModal({ item, onClose }: { item: MaintenanceItem; onClose: () => void }) {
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
