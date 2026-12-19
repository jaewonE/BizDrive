import { useMutation, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from '../../api/client'
import { formatDateTime } from '../../lib/format'
import { Badge, Button, ErrorNote, Panel, Photo } from '../../ui'
import { ANALYSIS } from '../../ui/status'
import { CHECK_REASON, PHASE } from './labels'
import { currentPhoto, type TripDetail } from './queries'

function PhotoCard({ trip, phase, onReanalyze, busy }: { trip: TripDetail; phase: Schemas['Phase']; onReanalyze: (photoId: string) => void; busy: boolean }) {
  const photo = currentPhoto(trip, phase)
  const personal = trip.vehicle.kind === 'PERSONAL'
  const status = photo ? ANALYSIS[photo.analysis_status] : null
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <h3 className="text-sub">{PHASE[phase]} 사진</h3>
      <Photo url={photo?.url ?? null} alt={`${PHASE[phase]} 계기판`} />
      {photo ? (
        <>
          <div className="flex flex-wrap items-center gap-2">
            {status && <Badge tone={status.tone}>{status.label}</Badge>}
            {photo.analysis_status === 'NEEDS_CHECK' && photo.check_reason && <span className="text-control text-warning-fg">{CHECK_REASON[photo.check_reason]}</span>}
          </div>
          <dl className="grid grid-cols-[auto_1fr] gap-x-3 text-control text-muted">
            {personal && <><dt>촬영</dt><dd className="text-body">{photo.captured_at ? formatDateTime(photo.captured_at) : '미확인'}</dd></>}
            <dt>업로드</dt><dd className="text-body">{formatDateTime(photo.uploaded_at)}</dd>
          </dl>
          <div>
            <Button disabled={busy || !photo.uploaded_at} onClick={() => onReanalyze(photo.id)}>{busy ? '요청 중' : '재분석'}</Button>
          </div>
        </>
      ) : <p className="text-control text-muted">{phase === 'ARRIVAL' ? '도착 사진이 아직 없습니다' : '사진이 없습니다'}</p>}
    </div>
  )
}

export function PhotoPanel({ trip, onWatch }: { trip: TripDetail; onWatch: () => void }) {
  const qc = useQueryClient()
  const reanalyze = useMutation({
    mutationFn: (photoId: string) => unwrap(api.POST('/v1/photos/{photo_id}/analyze', { params: { path: { photo_id: photoId } } })),
    onSuccess: () => { onWatch(); qc.invalidateQueries({ queryKey: ['attempts'] }); qc.invalidateQueries({ queryKey: ['trip', trip.id] }) },
  })
  const replaced = trip.photos.filter((p) => !p.is_current).length
  return (
    <Panel title="사진">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <PhotoCard trip={trip} phase="DEPARTURE" busy={reanalyze.isPending} onReanalyze={reanalyze.mutate} />
        <PhotoCard trip={trip} phase="ARRIVAL" busy={reanalyze.isPending} onReanalyze={reanalyze.mutate} />
      </div>
      {reanalyze.isError && <div className="mt-4"><ErrorNote error={reanalyze.error} /></div>}
      {reanalyze.isSuccess && <p role="status" className="mt-4 text-control text-muted">재분석을 요청했습니다. 결과는 판독 로그와 제안값에 나옵니다. 최종값은 바뀌지 않습니다.</p>}
      {replaced > 0 && <p className="mt-4 text-control text-muted">다시 찍어 교체된 이전 사진 {replaced}장의 판독은 판독 로그에 남아 있습니다.</p>}
    </Panel>
  )
}
