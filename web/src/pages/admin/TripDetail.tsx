import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { ApiError, api, unwrap } from '../../api/client'
import { IssueList } from '../../features/trips/IssueList'
import { AttemptsPanel, LogPanel } from '../../features/trips/LogPanels'
import { PhotoPanel } from '../../features/trips/PhotoPanel'
import { RefuelPanel } from '../../features/trips/RefuelPanel'
import { TripBadges } from '../../features/trips/TripBadges'
import { ValuesPanel } from '../../features/trips/ValuesPanel'
import { currentPhoto, getTrip, isAnalyzing, listTrips, type TripDetail as Detail, type TripFilters } from '../../features/trips/queries'
import { formatDateTime } from '../../lib/format'
import { Button, ErrorNote, Loading, PageTitle } from '../../ui'
import { VEHICLE_KIND } from '../../ui/status'

const POLL_MS = 2000
const WATCH_MS = 30_000

function Notice({ tone, children }: { tone: 'success' | 'warning'; children: React.ReactNode }) {
  return <div role="status" className={`mb-4 rounded-control px-4 py-3 text-control ${tone === 'success' ? 'bg-success-bg text-success-fg' : 'bg-warning-bg text-warning-fg'}`}>{children}</div>
}

function ActionError({ error }: { error: unknown }) {
  if (error instanceof ApiError && error.code === 'VERSION_CONFLICT') {
    return <Notice tone="warning">{error.message} 최신 값을 다시 불러왔습니다. 내용을 확인하고 다시 시도하세요.</Notice>
  }
  const reasons = error instanceof ApiError && Array.isArray((error.body.details as { reasons?: unknown } | undefined)?.reasons) ? ((error.body.details as { reasons: unknown[] }).reasons.map(String)) : []
  return (
    <div className="mb-4">
      <ErrorNote error={error} />
      {reasons.length > 0 && <ul className="mt-2 list-inside list-disc text-control text-danger-fg">{reasons.map((r) => <li key={r}>{r}</li>)}</ul>}
    </div>
  )
}

function TripView({ id }: { id: string }) {
  const navigate = useNavigate()
  const location = useLocation()
  const qc = useQueryClient()
  const list = (location.state as { list?: string } | null)?.list ?? ''
  const [dirty, setDirty] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [info, setInfo] = useState<string | null>(null)
  const [watchUntil, setWatchUntil] = useState(0)
  const [now, setNow] = useState(() => Date.now())

  const trip = useQuery({
    queryKey: ['trip', id],
    queryFn: () => getTrip(id),
    refetchInterval: (query) => {
      const data = query.state.data
      const busy = data && (isAnalyzing(currentPhoto(data, 'DEPARTURE')) || isAnalyzing(currentPhoto(data, 'ARRIVAL')))
      return busy || Date.now() < watchUntil ? POLL_MS : false
    },
  })
  const watching = watchUntil > now
  useEffect(() => {
    if (watchUntil <= Date.now()) return
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [watchUntil])

  const report = useCallback((e: unknown) => { setInfo(null); setError(e) }, [])
  const refresh = () => { qc.invalidateQueries({ queryKey: ['trip', id] }); qc.invalidateQueries({ queryKey: ['trips'] }); qc.invalidateQueries({ queryKey: ['logs', id] }) }

  async function goNext(current: Detail) {
    const search = new URLSearchParams(list)
    const filters: TripFilters = {
      vehicle_kind: current.vehicle.kind,
      vehicle_id: search.get('vehicle') || undefined,
      employee_id: search.get('employee') || undefined,
      from: search.get('from') || undefined,
      to: search.get('to') || undefined,
      review_status: 'UNCONFIRMED',
      sort: 'needs_attention',
      page_size: 20,
    }
    const next = (await listTrips(filters)).items.find((t) => t.id !== current.id)
    if (next) navigate(`/admin/trips/${next.id}`, { state: { list }, replace: true })
    else setInfo('다음 미확인 건이 없습니다. 모두 확인했습니다.')
  }

  const review = useMutation({
    mutationFn: (action: 'CONFIRM' | 'REOPEN') => unwrap(api.POST('/v1/trips/{trip_id}/review', { params: { path: { trip_id: id } }, body: { action, version: trip.data!.version } })).then((result) => ({ action, result })),
    onSuccess: async ({ action, result }) => {
      setError(null)
      refresh()
      if (action === 'CONFIRM') await goNext(result).catch(report)
      else setInfo('확인을 취소했습니다')
    },
    onError: (e) => { refresh(); report(e) },
  })

  if (trip.isPending) return <Loading />
  if (trip.isError) return <ErrorNote error={trip.error} onRetry={() => trip.refetch()} />
  const t = trip.data

  const errorIssue = t.issues.find((i) => i.severity === 'ERROR')
  const blocker =
    t.status === 'CANCELLED' ? '취소된 운행입니다'
    : t.status === 'IN_PROGRESS' ? '도착이 등록되지 않아 확인할 수 없습니다'
    : errorIssue ? `오류가 있어 확인할 수 없습니다. ${errorIssue.message}`
    : dirty ? '저장하지 않은 변경이 있습니다'
    : null
  const confirmed = t.review_status === 'CONFIRMED'
  const attemptsPoll = watching || isAnalyzing(currentPhoto(t, 'DEPARTURE')) || isAnalyzing(currentPhoto(t, 'ARRIVAL')) ? POLL_MS : false

  return (
    <>
      <Link to={`/admin/trips${list ? `?${list}` : ''}`} className="mb-2 inline-flex items-center gap-1 text-control font-medium text-brand hover:underline"><ArrowLeft size={16} />운행 기록</Link>
      <PageTitle
        actions={
          <div className="flex flex-col items-end gap-1">
            {confirmed
              ? <Button disabled={review.isPending} onClick={() => review.mutate('REOPEN')}>{review.isPending ? '처리 중' : '확인 취소'}</Button>
              : <Button variant="primary" disabled={blocker != null || review.isPending} onClick={() => review.mutate('CONFIRM')}>{review.isPending ? '확인 중' : '확인'}</Button>}
            {!confirmed && blocker && <p className="max-w-80 text-right text-control text-danger-fg">{blocker}</p>}
          </div>
        }>
        {t.vehicle.plate_no} 운행
      </PageTitle>
      <div className="mb-6 flex flex-wrap items-center gap-x-4 gap-y-2 text-label">
        <TripBadges trip={t} />
        <span>{t.employee.name} <span className="text-muted">{t.department}</span></span>
        <span className="text-muted">{VEHICLE_KIND[t.vehicle.kind]}차량 · {t.vehicle.model} · {formatDateTime(t.started_at)} 출발</span>
        {confirmed && t.reviewed_by && <span className="text-muted">{t.reviewed_by.name} · {formatDateTime(t.reviewed_at)} 확인</span>}
      </div>

      {error != null && <ActionError error={error} />}
      {info && <Notice tone="success">{info}</Notice>}
      <IssueList issues={t.issues} />

      <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-2">
        <PhotoPanel trip={t} onWatch={() => { setWatchUntil(Date.now() + WATCH_MS); setNow(Date.now()) }} />
        <div className="flex flex-col gap-6">
          <ValuesPanel trip={t} report={report} onDirty={setDirty} />
          <RefuelPanel trip={t} report={report} />
        </div>
      </div>
      <div className="mt-6 flex flex-col gap-6">
        <AttemptsPanel trip={t} refetchMs={attemptsPoll} />
        <LogPanel tripId={id} />
      </div>
    </>
  )
}

export default function TripDetail() {
  const { tripId } = useParams()
  return tripId ? <TripView key={tripId} id={tripId} /> : null
}
