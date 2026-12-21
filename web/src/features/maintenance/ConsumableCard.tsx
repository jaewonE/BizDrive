import type { Schemas } from '../../api/client'
import { MAINTENANCE_KIND_LABEL } from '../admin/shared'
import { EMPTY, formatDate, formatKm } from '../../lib/format'
import { Button } from '../../ui'
import { Gauge } from './Gauge'

type Item = Schemas['MaintenanceStatus']

export function ConsumableCard({ item, onInterval, onRecord, onHistory }: {
  item: Item
  onInterval: () => void
  onRecord: () => void
  onHistory: () => void
}) {
  const remaining = item.interval_km != null && item.elapsed_km != null ? 1 - item.elapsed_km / item.interval_km : 1
  const next = item.interval_km != null && item.last_odometer_km != null ? item.last_odometer_km + item.interval_km : null
  return (
    <section className="glass flex flex-col gap-4 p-6">
      <div className="flex items-center gap-6">
        <div className="flex flex-col items-center gap-1">
          <Gauge state={item.state} remaining={remaining} />
          <h2 className="text-label font-semibold">{MAINTENANCE_KIND_LABEL[item.kind]}</h2>
        </div>
        <dl className="flex min-w-0 flex-1 flex-col gap-3 tabular-nums">
          <div>
            <dt className="text-control text-muted">교환주기</dt>
            <dd className="text-sub font-semibold text-title">{item.interval_km == null ? '미설정' : formatKm(item.interval_km)}</dd>
          </div>
          <div>
            <dt className="text-control text-muted">최종교환{item.last_replaced_on ? `(${formatDate(item.last_replaced_on)})` : ''}</dt>
            <dd className="text-sub font-semibold text-title">{item.last_odometer_km == null ? EMPTY : formatKm(item.last_odometer_km)}</dd>
          </div>
          <div>
            <dt className="text-control text-muted">다음주기</dt>
            <dd className="text-sub font-semibold text-brand">{next == null ? EMPTY : formatKm(next)}</dd>
          </div>
        </dl>
      </div>
      <div className="flex flex-wrap justify-end gap-2">
        <Button onClick={onHistory}>이력</Button>
        <Button onClick={onInterval}>주기 설정</Button>
        <Button onClick={onRecord}>교체 등록</Button>
      </div>
    </section>
  )
}
