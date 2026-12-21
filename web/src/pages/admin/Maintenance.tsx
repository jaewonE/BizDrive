import { useQuery } from '@tanstack/react-query'
import { ArrowDown, ArrowUp } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, unwrap, type Schemas } from '../../api/client'
import { MAINTENANCE_KIND_LABEL, MAINTENANCE_KINDS, MAINTENANCE_STATE } from '../../features/admin/shared'
import { PLACE_LABEL } from '../../features/maintenance/labels'
import { PolicyModal } from '../../features/maintenance/PolicyModal'
import { useFleetStatus } from '../../features/maintenance/useFleetStatus'
import { Notice } from '../../features/reservations/Notice'
import { formatKm } from '../../lib/format'
import { Badge, Button, Empty, ErrorNote, Loading, PageTitle } from '../../ui'

type Item = Schemas['MaintenanceStatus']
type SortKey = 'overdue' | 'dueSoon' | 'notSet' | 'model' | 'place'

const GRID = 'grid grid-cols-[4.5rem_4.5rem_4.5rem_minmax(0,1fr)_5rem] items-center gap-3 px-5 lg:grid-cols-[4.5rem_4.5rem_4.5rem_minmax(10rem,14rem)_5rem_minmax(0,1fr)]'
const COLUMNS: { key: SortKey; label: string; className: string }[] = [
  { key: 'overdue', label: '초과', className: 'justify-center' },
  { key: 'dueSoon', label: '임박', className: 'justify-center' },
  { key: 'notSet', label: '미설정', className: 'justify-center' },
  { key: 'model', label: '차량', className: '' },
  { key: 'place', label: '위치', className: '' },
]
const PLACE_ORDER = { IN_USE: 0, RESERVED: 1, IDLE: 2 }

const COUNT_TONE: Record<'danger' | 'warning' | 'neutral', string> = {
  danger: 'bg-danger-bg text-danger-fg',
  warning: 'bg-warning-bg text-warning-fg',
  neutral: 'border border-blue-200 bg-soft text-muted',
}

function Count({ value, tone }: { value: number; tone: keyof typeof COUNT_TONE }) {
  return (
    <div className="flex justify-center">
      {value === 0
        ? <span className="text-sub text-muted">0</span>
        : <span className={`inline-flex h-9 min-w-9 items-center justify-center rounded-pill px-2 text-sub font-semibold ${COUNT_TONE[tone]}`}>{value}</span>}
    </div>
  )
}

export default function Maintenance() {
  const [policyOpen, setPolicyOpen] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const vehicles = useQuery({ queryKey: ['vehicles', 'corporate'], queryFn: () => unwrap(api.GET('/v1/vehicles', { params: { query: { kind: 'CORPORATE' } } })) })
  const maintenance = useQuery({ queryKey: ['maintenance'], queryFn: () => unwrap(api.GET('/v1/admin/maintenance')) })
  const fleet = useFleetStatus()

  const itemsOf = (vehicleId: string): Item[] =>
    (maintenance.data?.filter((i) => i.vehicle.id === vehicleId) ?? []).sort((a, b) => MAINTENANCE_KINDS.indexOf(a.kind) - MAINTENANCE_KINDS.indexOf(b.kind))
  const counts = { OVERDUE: 0, DUE_SOON: 0, NOT_SET: 0 }
  for (const item of maintenance.data ?? []) if (item.state !== 'OK') counts[item.state] += 1
  const [sort, setSort] = useState<{ key: SortKey; dir: 'asc' | 'desc' }>({ key: 'overdue', dir: 'desc' })
  const toggle = (key: SortKey) => setSort((cur) => cur.key === key
    ? { key, dir: cur.dir === 'desc' ? 'asc' : 'desc' }
    : { key, dir: key === 'model' || key === 'place' ? 'asc' : 'desc' })
  const rows = (vehicles.data ?? []).map((vehicle) => {
    const items = itemsOf(vehicle.id)
    const count = (state: Item['state']) => items.filter((i) => i.state === state).length
    const place = fleet.isPending || fleet.isError ? null : fleet.placeOf(vehicle.id).state
    return { vehicle, items, overdue: count('OVERDUE'), dueSoon: count('DUE_SOON'), notSet: count('NOT_SET'), placeOrder: place ? PLACE_ORDER[place] : 3, place: place ? PLACE_LABEL[place] : null }
  }).sort((a, b) => {
    const value = (r: typeof a) => sort.key === 'model' ? r.vehicle.model : sort.key === 'place' ? r.placeOrder : r[sort.key]
    const [x, y] = [value(a), value(b)]
    const diff = typeof x === 'string' ? x.localeCompare(String(y), 'ko') : Number(x) - Number(y)
    return (sort.dir === 'desc' ? -diff : diff) || a.vehicle.model.localeCompare(b.vehicle.model, 'ko') || a.vehicle.plate_no.localeCompare(b.vehicle.plate_no)
  })
  const query = vehicles.isPending || maintenance.isPending ? null : vehicles.error ?? maintenance.error

  return (
    <>
      <PageTitle actions={
        <>
          {maintenance.data && (
            <div className="flex flex-wrap gap-2">
              <Badge tone="danger">초과 {counts.OVERDUE}</Badge>
              <Badge tone="warning">임박 {counts.DUE_SOON}</Badge>
              <Badge tone="neutral">미설정 {counts.NOT_SET}</Badge>
            </div>
          )}
          <Button variant="primary" onClick={() => { setNotice(null); setPolicyOpen(true) }}>정비 정책</Button>
        </>
      }>정비</PageTitle>
      {notice && <div className="mb-4"><Notice tone="success">{notice}</Notice></div>}
      {vehicles.isPending || maintenance.isPending ? <Loading />
        : query ? <ErrorNote error={query} onRetry={() => { void vehicles.refetch(); void maintenance.refetch() }} />
        : vehicles.data!.length === 0 ? <Empty>등록된 법인차량이 없습니다</Empty>
        : (
          <div className="glass divide-y divide-blue-200 overflow-hidden">
            <div className={`${GRID} bg-row-head py-2 text-control font-semibold text-muted`}>
              {COLUMNS.map((c) => (
                <button key={c.key} type="button" onClick={() => toggle(c.key)} aria-sort={sort.key === c.key ? (sort.dir === 'desc' ? 'descending' : 'ascending') : 'none'}
                  className={`flex items-center gap-1 rounded-tab py-1 hover:text-title ${c.className} ${sort.key === c.key ? 'text-title' : ''}`}>
                  {c.label}
                  {sort.key === c.key && (sort.dir === 'desc' ? <ArrowDown size={14} /> : <ArrowUp size={14} />)}
                </button>
              ))}
              <span className="hidden lg:block">항목 상태</span>
            </div>
            {rows.map((row) => {
              const { vehicle: v, items, place } = row
              return (
                <Link key={v.id} to={`/admin/maintenance/${v.id}`} className={`${GRID} py-2.5 hover:bg-row-hover`}>
                  <Count value={row.overdue} tone="danger" />
                  <Count value={row.dueSoon} tone="warning" />
                  <Count value={row.notSet} tone="neutral" />
                  <div className="min-w-0">
                    <p className="truncate text-sub font-semibold text-title">{v.model}</p>
                    <p className="truncate text-control text-muted">{v.current_odo_km == null ? v.plate_no : `${v.plate_no} · ${formatKm(v.current_odo_km)}`}</p>
                  </div>
                  <div>{place ? <Badge tone={place.tone}>{place.label}</Badge> : null}</div>
                  <div className="hidden lg:block">
                    {items.length === 0
                      ? <p className="text-control text-muted">정비 정책이 없습니다</p>
                      : (
                        <ul className="flex flex-wrap gap-2">
                          {items.map((i) => <li key={i.kind}><Badge tone={MAINTENANCE_STATE[i.state].tone}>{MAINTENANCE_KIND_LABEL[i.kind]} {MAINTENANCE_STATE[i.state].label}</Badge></li>)}
                        </ul>
                      )}
                  </div>
                </Link>
              )
            })}
          </div>
        )}
      {policyOpen && <PolicyModal onClose={() => setPolicyOpen(false)} onSaved={(message) => { setPolicyOpen(false); setNotice(message) }} />}
    </>
  )
}
