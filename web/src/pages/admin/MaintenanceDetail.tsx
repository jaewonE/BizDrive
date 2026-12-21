import { useQuery } from '@tanstack/react-query'
import { ChevronLeft } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, unwrap, type Schemas } from '../../api/client'
import { MAINTENANCE_KIND_LABEL, MAINTENANCE_KINDS } from '../../features/admin/shared'
import { ConsumableCard } from '../../features/maintenance/ConsumableCard'
import { AddRecordModal, HistoryModal, IntervalModal } from '../../features/maintenance/Modals'
import { PlacePanel } from '../../features/maintenance/PlacePanel'
import { PolicyModal } from '../../features/maintenance/PolicyModal'
import { useFleetStatus } from '../../features/maintenance/useFleetStatus'
import { VehicleImage } from '../../features/maintenance/VehicleImage'
import { Notice } from '../../features/reservations/Notice'
import { formatKm } from '../../lib/format'
import { Button, Empty, ErrorNote, Loading, PageTitle } from '../../ui'

type Item = Schemas['MaintenanceStatus']
type Target = { kind: 'interval' | 'record' | 'history'; item: Item }

export default function MaintenanceDetail() {
  const { vehicleId = '' } = useParams()
  const [target, setTarget] = useState<Target | null>(null)
  const [policyOpen, setPolicyOpen] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)

  const vehicles = useQuery({ queryKey: ['vehicles', 'corporate'], queryFn: () => unwrap(api.GET('/v1/vehicles', { params: { query: { kind: 'CORPORATE' } } })) })
  const maintenance = useQuery({ queryKey: ['maintenance'], queryFn: () => unwrap(api.GET('/v1/admin/maintenance')) })
  const fleet = useFleetStatus()

  const vehicle = vehicles.data?.find((v) => v.id === vehicleId)
  const items = (maintenance.data?.filter((i) => i.vehicle.id === vehicleId) ?? []).sort((a, b) => MAINTENANCE_KINDS.indexOf(a.kind) - MAINTENANCE_KINDS.indexOf(b.kind))
  const error = vehicles.error ?? maintenance.error

  const saved = (message: string) => { setTarget(null); setPolicyOpen(false); setNotice(message) }
  const label = (item: Item) => `${item.vehicle.plate_no} ${MAINTENANCE_KIND_LABEL[item.kind]}`

  return (
    <>
      <Link to="/admin/maintenance" className="mb-2 inline-flex items-center gap-1 text-control font-medium text-muted hover:text-title"><ChevronLeft size={16} />정비</Link>
      {vehicles.isPending || maintenance.isPending ? <Loading />
        : error ? <ErrorNote error={error} onRetry={() => { void vehicles.refetch(); void maintenance.refetch() }} />
        : !vehicle ? <Empty>차량을 찾을 수 없습니다</Empty>
        : (
          <>
            <PageTitle actions={<Button variant="primary" onClick={() => { setNotice(null); setPolicyOpen(true) }}>정비 정책</Button>}>
              {vehicle.plate_no} · {vehicle.model}
            </PageTitle>
            {notice && <div className="mb-4"><Notice tone="success">{notice}</Notice></div>}
            <div className="grid gap-6 lg:grid-cols-[minmax(280px,1fr)_minmax(0,2fr)]">
              <div className="flex flex-col gap-6">
                <VehicleImage model={vehicle.model} />
                <section className="glass p-6">
                  <p className="text-control text-muted">누적 주행거리</p>
                  <p className="text-metric font-semibold tabular-nums text-title">{formatKm(vehicle.current_odo_km)}</p>
                </section>
                {!fleet.isPending && !fleet.isError && <PlacePanel place={fleet.placeOf(vehicle.id)} />}
              </div>
              {items.length === 0 ? (
                <section className="glass flex flex-col items-center gap-4 p-6">
                  <Empty>이 차종의 정비 정책이 없습니다</Empty>
                  <Button onClick={() => setPolicyOpen(true)}>정비 정책 설정</Button>
                </section>
              ) : (
                <div className="grid gap-6 xl:grid-cols-2">
                  {items.map((item) => (
                    <ConsumableCard key={item.kind} item={item}
                      onInterval={() => { setNotice(null); setTarget({ kind: 'interval', item }) }}
                      onRecord={() => { setNotice(null); setTarget({ kind: 'record', item }) }}
                      onHistory={() => setTarget({ kind: 'history', item })} />
                  ))}
                </div>
              )}
            </div>
          </>
        )}
      {target?.kind === 'interval' && <IntervalModal item={target.item} onClose={() => setTarget(null)} onSaved={() => saved(`${label(target.item)} 주기를 저장했습니다`)} />}
      {target?.kind === 'record' && <AddRecordModal item={target.item} onClose={() => setTarget(null)} onSaved={() => saved(`${label(target.item)} 교체를 등록했습니다`)} />}
      {target?.kind === 'history' && <HistoryModal item={target.item} onClose={() => setTarget(null)} />}
      {policyOpen && vehicle && <PolicyModal initialModel={vehicle.model} onClose={() => setPolicyOpen(false)} onSaved={saved} />}
    </>
  )
}
