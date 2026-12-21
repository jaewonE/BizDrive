import { Download } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import type { Schemas } from '../../api/client'
import { ExportDialog } from '../../features/trips/ExportDialog'
import { TripBadges } from '../../features/trips/TripBadges'
import { useEmployees, useTrips, useVehicles, type Trip, type TripFilters } from '../../features/trips/queries'
import { presetRange, type RangePreset } from '../../features/admin/shared'
import { EMPTY, formatDateTime, formatKm, formatNumber } from '../../lib/format'
import { Button, Empty, ErrorNote, Field, Input, Loading, PageTitle, Panel, Select, Tabs, type Column } from '../../ui'
import { Table } from '../../ui'

const PAGE_SIZE = 50
const TABS = [{ value: 'CORPORATE' as const, label: '법인차량' }, { value: 'PERSONAL' as const, label: '개인차량' }]
const REVIEW_OPTIONS = [{ value: '', label: '전체' }, { value: 'UNCONFIRMED', label: '미확인' }, { value: 'CONFIRMED', label: '확인' }]

const RANGES: { value: RangePreset; label: string }[] = [
  { value: 'TODAY', label: '오늘' }, { value: 'DAY', label: '하루 전' }, { value: 'WEEK', label: '일주일 전' }, { value: 'MONTH', label: '한 달 전' }, { value: 'ALL', label: '전체' },
]

const route = (trip: Trip) => [trip.origin, ...trip.waypoints, trip.destination].filter(Boolean).join(' → ') || EMPTY

export default function Trips() {
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const kind = (params.get('kind') === 'PERSONAL' ? 'PERSONAL' : 'CORPORATE') as Schemas['VehicleKind']
  const vehicleId = params.get('vehicle') ?? ''
  const employeeId = params.get('employee') ?? ''
  const from = params.get('from') ?? ''
  const to = params.get('to') ?? ''
  const review = params.get('review') ?? ''
  const page = Math.max(1, Number(params.get('page')) || 1)

  const [exporting, setExporting] = useState(false)
  const [exported, setExported] = useState<{ blankDistanceCount: number; filename: string } | null>(null)

  const vehicles = useVehicles(kind)
  const employees = useEmployees()
  const filters: TripFilters = {
    vehicle_kind: kind,
    vehicle_id: vehicleId || undefined,
    employee_id: employeeId || undefined,
    from: from || undefined,
    to: to || undefined,
    review_status: (review || undefined) as Schemas['ReviewStatus'] | undefined,
    sort: 'needs_attention',
    page,
    page_size: PAGE_SIZE,
  }
  const trips = useTrips(filters)

  /** 필터를 바꾸면 1쪽으로 돌아간다. 빈 값은 주소에서 뺀다 */
  function set(changes: Record<string, string>, resetPage = true) {
    const next = new URLSearchParams(params)
    for (const [key, value] of Object.entries(changes)) {
      if (value) next.set(key, value)
      else next.delete(key)
    }
    if (resetPage) next.delete('page')
    setParams(next, { replace: true })
  }
  const switchKind = (value: Schemas['VehicleKind']) => setParams(value === 'PERSONAL' ? { kind: value } : {}, { replace: true })
  const open = (trip: Trip) => navigate(`/admin/trips/${trip.id}`, { state: { list: params.toString() } })

  const columns: Column<Trip>[] = [
    { key: 'started', header: '출발 일시', render: (t) => <span className="whitespace-nowrap">{formatDateTime(t.started_at)}</span> },
    { key: 'ended', header: '도착 일시', render: (t) => <span className="whitespace-nowrap">{formatDateTime(t.ended_at)}</span> },
    { key: 'vehicle', header: '차량', render: (t) => <span className="whitespace-nowrap">{t.vehicle.plate_no} <span className="text-muted">{t.vehicle.model}</span></span> },
    { key: 'user', header: '사용자', render: (t) => <span className="whitespace-nowrap">{t.employee.name} <span className="text-muted">{t.department}</span></span> },
    { key: 'route', header: '구간', render: (t) => <span className="block max-w-64 truncate" title={route(t)}>{route(t)}</span> },
    { key: 'dep', header: '출발 ODO', align: 'right', render: (t) => formatNumber(t.departure_odo_km) },
    { key: 'arr', header: '도착 ODO', align: 'right', render: (t) => formatNumber(t.arrival_odo_km) },
    { key: 'dist', header: '거리', align: 'right', render: (t) => formatKm(t.distance_km) },
    { key: 'state', header: '상태', render: (t) => <TripBadges trip={t} /> },
  ]

  // 날짜 칸을 직접 고쳐 어느 기간과도 맞지 않으면 선택 없음으로 둔다
  const currentRange = RANGES.find((r) => { const range = presetRange(r.value); return range.from === from && range.to === to })?.value ?? ('' as RangePreset)
  const total = trips.data?.total ?? 0
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE))

  return (
    <>
      <PageTitle actions={<Button variant="primary" onClick={() => setExporting(true)}><Download size={16} />엑셀 내려받기</Button>}>운행 기록</PageTitle>
      <Panel>
        <div className="mb-4 flex flex-wrap items-center gap-x-6 gap-y-3">
          <Tabs label="차량 구분" value={kind} options={TABS} onChange={switchKind} />
          <Tabs label="기간" value={currentRange} options={RANGES} onChange={(value) => set(presetRange(value))} />
        </div>
        <div className="mb-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <Field label="차량">
            {(id) => (
              <Select id={id} value={vehicleId} onChange={(e) => set({ vehicle: e.target.value })}>
                <option value="">전체</option>
                {vehicles.data?.map((v) => <option key={v.id} value={v.id}>{v.plate_no} {v.model}</option>)}
              </Select>
            )}
          </Field>
          <Field label="사용자">
            {(id) => (
              <Select id={id} value={employeeId} onChange={(e) => set({ employee: e.target.value })}>
                <option value="">전체</option>
                {employees.data?.map((e) => <option key={e.id} value={e.id}>{e.name} ({e.department})</option>)}
              </Select>
            )}
          </Field>
          <Field label="출발일 시작">{(id) => <Input id={id} type="date" value={from} max={to || undefined} onChange={(e) => set({ from: e.target.value })} />}</Field>
          <Field label="출발일 끝">{(id) => <Input id={id} type="date" value={to} min={from || undefined} onChange={(e) => set({ to: e.target.value })} />}</Field>
          <Field label="확인 상태">
            {(id) => <Select id={id} value={review} onChange={(e) => set({ review: e.target.value })}>{REVIEW_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</Select>}
          </Field>
        </div>

        {exported && (
          <div role="status" className={`mb-4 flex flex-wrap items-center justify-between gap-3 rounded-control px-4 py-3 text-control ${exported.blankDistanceCount > 0 ? 'bg-warning-bg text-warning-fg' : 'bg-success-bg text-success-fg'}`}>
            <span>
              {exported.filename} 파일을 내려받았습니다.
              {exported.blankDistanceCount > 0 && ` 거리를 비워 둔 행이 ${exported.blankDistanceCount}건 있습니다. 판독 실패, 도착 전, 도착이 출발보다 작은 기록입니다.`}
            </span>
            <Button onClick={() => setExported(null)}>닫기</Button>
          </div>
        )}

        {trips.isPending ? <Loading /> : !trips.data ? <ErrorNote error={trips.error} onRetry={() => trips.refetch()} /> : (
          <>
            <div className="hidden md:block">
              <Table columns={columns} rows={trips.data.items} rowKey={(t) => t.id} onRowClick={open} empty="조건에 맞는 운행 기록이 없습니다" />
            </div>
            <div className="md:hidden">
              {trips.data.items.length === 0 ? <Empty>조건에 맞는 운행 기록이 없습니다</Empty> : (
                <ul>
                  {trips.data.items.map((t) => (
                    <li key={t.id} className="border-b border-blue-200 last:border-b-0">
                      <Link to={`/admin/trips/${t.id}`} state={{ list: params.toString() }} className="flex flex-col gap-2 py-3">
                        <div className="flex items-center justify-between gap-3">
                          <span className="font-semibold text-title">{t.vehicle.plate_no} <span className="font-normal text-muted">{t.vehicle.model}</span></span>
                          <div className="flex flex-col text-control text-muted">
                            <span>출발 {formatDateTime(t.started_at)}</span>
                            <span>도착 {formatDateTime(t.ended_at)}</span>
                          </div>
                        </div>
                        <div className="text-label">{t.employee.name} <span className="text-muted">{route(t)}</span></div>
                        <div className="text-label tabular-nums">{formatNumber(t.departure_odo_km)} → {formatNumber(t.arrival_odo_km)} <span className="font-semibold text-title">{formatKm(t.distance_km)}</span></div>
                        <TripBadges trip={t} />
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            {pages > 1 && (
              <div className="mt-4 flex items-center justify-between gap-3">
                <Button disabled={page <= 1} onClick={() => set({ page: String(page - 1) }, false)}>이전</Button>
                <span className="text-control text-muted">{page} / {pages} · 총 {total}건</span>
                <Button disabled={page >= pages} onClick={() => set({ page: String(page + 1) }, false)}>다음</Button>
              </div>
            )}
          </>
        )}
      </Panel>
      {exporting && (
        <ExportDialog kind={kind} initial={{ vehicleId, employeeId, from, to }} onClose={() => setExporting(false)}
          onDone={(result) => { setExporting(false); setExported(result) }} />
      )}
    </>
  )
}
