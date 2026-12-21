import { useQueries, useQuery } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from '../../api/client'
import { formatDateTime, formatNumber } from '../../lib/format'
import { Empty, ErrorNote, Loading, Panel, Table, type Column } from '../../ui'
import { ACTOR, ENGINE, FIELD, OUTCOME, PHASE } from './labels'
import type { TripDetail } from './queries'

type Row = Schemas['Attempt'] & { photoId: string; phase: Schemas['Phase']; current: boolean }

export function AttemptsPanel({ trip, refetchMs }: { trip: TripDetail; refetchMs: number | false }) {
  const results = useQueries({
    queries: trip.photos.map((photo) => ({
      queryKey: ['attempts', photo.id],
      queryFn: () => unwrap(api.GET('/v1/photos/{photo_id}/attempts', { params: { path: { photo_id: photo.id } } })),
      refetchInterval: refetchMs,
      refetchIntervalInBackground: false,
    })),
  })
  const failed = results.find((r) => r.isError && !r.data)
  const loading = results.some((r) => r.isPending)
  const rows: Row[] = results
    .flatMap((r, i) => (r.data ?? []).map((a) => ({ ...a, photoId: trip.photos[i].id, phase: trip.photos[i].phase, current: trip.photos[i].is_current })))
    .sort((a, b) => a.created_at.localeCompare(b.created_at) || a.id - b.id)
  const columns: Column<Row>[] = [
    { key: 'at', header: '시각', render: (a) => <span className="whitespace-nowrap">{formatDateTime(a.created_at)}</span> },
    { key: 'phase', header: '사진', render: (a) => <span className="whitespace-nowrap">{PHASE[a.phase]}{a.current ? '' : ' (이전)'}</span> },
    { key: 'kind', header: '구분', render: (a) => (a.kind === 'INITIAL' ? '최초' : '재분석') },
    { key: 'engine', header: '엔진', render: (a) => <span className="whitespace-nowrap">{ENGINE[a.engine]}</span> },
    { key: 'outcome', header: '결과', render: (a) => OUTCOME[a.outcome] },
    { key: 'value', header: '판독값', align: 'right', render: (a) => (a.value_km == null ? '-' : `${formatNumber(a.value_km)} km`) },
    { key: 'reason', header: '사유', render: (a) => a.reason ?? '-' },
    { key: 'ms', header: '시간', align: 'right', render: (a) => `${formatNumber(a.latency_ms)} ms` },
    { key: 'cost', header: '비용', align: 'right', render: (a) => `$${a.cost_usd.toFixed(4)}` },
  ]
  return (
    <Panel title="판독 로그">
      {failed ? <ErrorNote error={failed.error} onRetry={() => failed.refetch()} /> : loading ? <Loading /> : <Table columns={columns} rows={rows} rowKey={(a) => `${a.photoId}-${a.id}`} empty="판독 기록이 없습니다" />}
    </Panel>
  )
}

const show = (value: unknown) => (value == null || value === '' ? '-' : typeof value === 'object' ? JSON.stringify(value) : String(value))

function changes(log: Schemas['AuditLog']) {
  const before = log.before ?? {}
  const after = log.after ?? {}
  return [...new Set([...Object.keys(before), ...Object.keys(after)])]
    .filter((key) => key !== 'version' && JSON.stringify(before[key]) !== JSON.stringify(after[key]))
    .map((key) => ({ key, label: FIELD[key] ?? key, before: before[key], after: after[key] }))
}

export function LogPanel({ tripId }: { tripId: string }) {
  const logs = useQuery({
    queryKey: ['logs', tripId],
    queryFn: () => unwrap(api.GET('/v1/admin/logs', { params: { query: { entity: 'trip', entity_id: tripId, limit: 200 } } })),
  })
  const rows = [...(logs.data ?? [])].sort((a, b) => a.at.localeCompare(b.at) || a.id - b.id)
  return (
    <Panel title="변경 로그">
      {logs.isPending ? <Loading /> : logs.isError ? <ErrorNote error={logs.error} onRetry={() => logs.refetch()} /> : rows.length === 0 ? <Empty>변경 기록이 없습니다</Empty> : (
        <ol className="flex flex-col">
          {rows.map((log) => {
            const diff = changes(log)
            return (
              <li key={log.id} className="border-b border-blue-200 py-3 last:border-b-0">
                <div className="flex flex-wrap items-baseline gap-x-3 text-label">
                  <span className="text-muted tabular-nums">{formatDateTime(log.at)}</span>
                  <span className="font-semibold text-title">{ACTOR[log.actor_type]}{log.actor_name ? ` ${log.actor_name}` : ''}</span>
                  <span className="text-muted">{log.action}</span>
                </div>
                {diff.length > 0 && (
                  <ul className="mt-1 text-control text-body">
                    {diff.map((d) => <li key={d.key}>{d.label}: {show(d.before)} → {show(d.after)}</li>)}
                  </ul>
                )}
              </li>
            )
          })}
        </ol>
      )}
    </Panel>
  )
}
