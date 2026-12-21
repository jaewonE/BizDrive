import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, ApiError, unwrap, type Schemas } from '../../api/client'
import { LIVE } from '../../features/reservations/queries'
import { LIVE_STATE } from '../../features/admin/shared'
import { formatKm } from '../../lib/format'
import { Badge, Button, ErrorNote, Field, Input, Loading, Modal, PageTitle, Panel, Select, Table, Tabs, type Column } from '../../ui'
import { VEHICLE_KIND } from '../../ui/status'

type Vehicle = Schemas['Vehicle']
type KindFilter = 'ALL' | Schemas['VehicleKind']

const KIND_TABS: { value: KindFilter; label: string }[] = [
  { value: 'ALL', label: '전체' },
  { value: 'CORPORATE', label: '법인' },
  { value: 'PERSONAL', label: '개인' },
]

export default function Vehicles() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [includeArchived, setIncludeArchived] = useState(false)
  const [kindFilter, setKindFilter] = useState<KindFilter>('ALL')
  const [notice, setNotice] = useState<{ tone: 'success' | 'info'; message: string } | null>(null)
  const [editing, setEditing] = useState<Vehicle | 'new' | null>(null)
  const [deleting, setDeleting] = useState<Vehicle | null>(null)

  const vehiclesQuery = useQuery({
    queryKey: ['vehicles', { includeArchived, kindFilter }],
    ...LIVE,
    queryFn: () =>
      unwrap(
        api.GET('/v1/vehicles', {
          params: {
            query: {
              include_archived: includeArchived,
              ...(kindFilter !== 'ALL' ? { kind: kindFilter } : {}),
            },
          },
        }),
      ),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: string) => unwrap(api.DELETE('/v1/vehicles/{vehicle_id}', { params: { path: { vehicle_id: id } } })),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ['vehicles'] })
      queryClient.invalidateQueries({ queryKey: ['maintenance'] })
      setDeleting(null)
      if (data.result === 'ARCHIVED') {
        setNotice({ tone: 'info', message: '이력이 있어 보관했습니다' })
      } else {
        setNotice({ tone: 'success', message: '차량을 삭제했습니다' })
      }
    },
    onError: (error) => {
      if (error instanceof ApiError && error.code === 'VERSION_CONFLICT') {
        queryClient.invalidateQueries({ queryKey: ['vehicles'] })
      }
    },
  })

  const columns: Column<Vehicle>[] = [
    {
      key: 'plate_no',
      header: '번호',
      render: (row) => <span className="whitespace-nowrap font-semibold text-title">{row.plate_no}</span>,
    },
    {
      key: 'kind',
      header: '구분',
      render: (row) => <Badge tone={row.kind === 'CORPORATE' ? 'info' : 'neutral'}>{VEHICLE_KIND[row.kind]}</Badge>,
    },
    {
      key: 'model',
      header: '차종',
      render: (row) => <span className="whitespace-nowrap">{row.model}</span>,
    },
    {
      key: 'current_odo_km',
      header: '현재 ODO',
      align: 'right',
      render: (row) =>
        row.last_trip && row.last_trip.review_status !== 'CONFIRMED' ? (
          <button
            type="button"
            className="whitespace-nowrap font-semibold text-brand underline hover:text-brand-hover"
            onClick={(e) => {
              e.stopPropagation()
              navigate(`/admin/trips/${row.last_trip!.id}`)
            }}
          >
            확인 필요
          </button>
        ) : (
          formatKm(row.current_odo_km)
        ),
    },
    {
      key: 'status',
      header: '상태',
      render: (row) => {
        const info = LIVE_STATE[row.live_state ?? (row.status === 'ARCHIVED' ? 'ARCHIVED' : 'AVAILABLE')]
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
              setEditing(row)
            }}
          >
            수정
          </Button>
          {row.status === 'ACTIVE' && (
            <Button
              variant="danger"
              onClick={(e) => {
                e.stopPropagation()
                setNotice(null)
                deleteMutation.reset()
                setDeleting(row)
              }}
            >
              삭제
            </Button>
          )}
        </div>
      ),
    },
  ]

  return (
    <div>
      <PageTitle>차량</PageTitle>

      {notice && (
        <div
          role="status"
          className={`mb-4 flex items-center justify-between gap-3 rounded-control px-4 py-3 text-control font-medium ${
            notice.tone === 'info' ? 'bg-info-bg text-info-fg' : 'bg-success-bg text-success-fg'
          }`}
        >
          <span>{notice.message}</span>
          <Button onClick={() => setNotice(null)}>닫기</Button>
        </div>
      )}

      <Panel
        title="차량 목록"
        actions={
          <>
            <label className="inline-flex h-[38px] cursor-pointer items-center gap-2 rounded-control border border-blue-200 bg-white/50 px-3 text-control text-title">
              <input
                type="checkbox"
                checked={includeArchived}
                onChange={(e) => setIncludeArchived(e.target.checked)}
                className="size-4 accent-brand"
              />
              보관 차량 보기
            </label>
            <Button
              variant="primary"
              onClick={() => {
                setNotice(null)
                setEditing('new')
              }}
            >
              <Plus size={16} />
              차량 추가
            </Button>
          </>
        }
      >
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <Tabs label="차량 구분" value={kindFilter} options={KIND_TABS} onChange={setKindFilter} />
          {vehiclesQuery.data && <span className="text-control text-muted">총 {vehiclesQuery.data.length}대</span>}
        </div>

        {vehiclesQuery.isLoading && <Loading />}
        {vehiclesQuery.isError && <ErrorNote error={vehiclesQuery.error} onRetry={() => vehiclesQuery.refetch()} />}
        {vehiclesQuery.data && (
          <Table
            columns={columns}
            rows={vehiclesQuery.data}
            rowKey={(row) => row.id}
            onRowClick={(row) => navigate(`/admin/maintenance/${row.id}`)}
            rowClickable={(row) => row.kind === 'CORPORATE' && row.status === 'ACTIVE'}
            empty={includeArchived ? '등록된 차량이 없습니다' : '사용 가능한 차량이 없습니다'}
          />
        )}
      </Panel>

      {editing && (
        <VehicleFormModal
          vehicle={editing === 'new' ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={(message) => {
            setEditing(null)
            setNotice({ tone: 'success', message })
          }}
        />
      )}

      {deleting && (
        <Modal
          title="차량 삭제"
          onClose={() => {
            if (!deleteMutation.isPending) setDeleting(null)
          }}
          footer={
            <>
              <Button disabled={deleteMutation.isPending} onClick={() => setDeleting(null)}>
                취소
              </Button>
              <Button
                variant="danger"
                disabled={deleteMutation.isPending}
                onClick={() => deleteMutation.mutate(deleting.id)}
              >
                {deleteMutation.isPending ? '처리 중...' : '삭제'}
              </Button>
            </>
          }
        >
          <p className="text-label text-body">
            <strong className="font-semibold text-title">
              {deleting.plate_no} ({deleting.model})
            </strong>{' '}
            차량을 삭제하시겠습니까?
          </p>
          <p className="mt-2 text-control text-muted">운행·예약·정비 이력이 있으면 삭제 대신 보관 처리됩니다.</p>
          {deleteMutation.isError && (
            <div className="mt-4">
              <ErrorNote error={deleteMutation.error} />
            </div>
          )}
        </Modal>
      )}
    </div>
  )
}

function VehicleFormModal({
  vehicle,
  onClose,
  onSaved,
}: {
  vehicle: Vehicle | null
  onClose: () => void
  onSaved: (message: string) => void
}) {
  const queryClient = useQueryClient()
  const [kind, setKind] = useState<Schemas['VehicleKind']>(vehicle?.kind ?? 'CORPORATE')
  const [plateNo, setPlateNo] = useState(vehicle?.plate_no ?? '')
  const [model, setModel] = useState(vehicle?.model ?? '')
  const [fieldError, setFieldError] = useState<string | null>(null)

  const mutation = useMutation({
    mutationFn: async () => {
      const trimmedPlate = plateNo.trim()
      const trimmedModel = model.trim()
      if (vehicle) {
        return unwrap(
          api.PATCH('/v1/vehicles/{vehicle_id}', {
            params: { path: { vehicle_id: vehicle.id } },
            body: { plate_no: trimmedPlate, model: trimmedModel },
          }),
        )
      }
      return unwrap(
        api.POST('/v1/vehicles', {
          body: { kind, plate_no: trimmedPlate, model: trimmedModel },
        }),
      )
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['vehicles'] })
      queryClient.invalidateQueries({ queryKey: ['maintenance'] })
      onSaved(vehicle ? '차량 정보를 수정했습니다' : '차량을 등록했습니다')
    },
    onError: (error) => {
      if (error instanceof ApiError && error.code === 'VERSION_CONFLICT') {
        queryClient.invalidateQueries({ queryKey: ['vehicles'] })
      }
    },
  })

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault()
    if (!plateNo.trim()) {
      setFieldError('차량 번호를 입력하세요')
      return
    }
    if (!model.trim()) {
      setFieldError('차종을 입력하세요')
      return
    }
    setFieldError(null)
    mutation.mutate()
  }

  return (
    <Modal
      title={vehicle ? '차량 수정' : '차량 등록'}
      onClose={() => {
        if (!mutation.isPending) onClose()
      }}
      footer={
        <>
          <Button disabled={mutation.isPending} onClick={onClose}>
            취소
          </Button>
          <Button type="submit" form="vehicle-form" variant="primary" disabled={mutation.isPending}>
            {mutation.isPending ? '저장 중...' : vehicle ? '수정' : '등록'}
          </Button>
        </>
      }
    >
      <form id="vehicle-form" onSubmit={handleSubmit} className="flex flex-col gap-4">
        {!vehicle && (
          <Field label="구분">
            {(id) => (
              <Select id={id} value={kind} onChange={(e) => setKind(e.target.value as Schemas['VehicleKind'])}>
                <option value="CORPORATE">법인</option>
                <option value="PERSONAL">개인</option>
              </Select>
            )}
          </Field>
        )}
        <Field label="차량 번호" error={!plateNo.trim() && fieldError ? fieldError : undefined}>
          {(id) => (
            <Input
              id={id}
              value={plateNo}
              maxLength={20}
              placeholder="예: 12가3456"
              onChange={(e) => setPlateNo(e.target.value)}
            />
          )}
        </Field>
        <Field label="차종" error={plateNo.trim() && !model.trim() && fieldError ? fieldError : undefined}>
          {(id) => (
            <Input
              id={id}
              value={model}
              maxLength={60}
              placeholder="예: 카니발"
              onChange={(e) => setModel(e.target.value)}
            />
          )}
        </Field>
        {mutation.isError && <ErrorNote error={mutation.error} />}
      </form>
    </Modal>
  )
}
