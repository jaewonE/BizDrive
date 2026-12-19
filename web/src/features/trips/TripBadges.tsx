import type { Trip } from './queries'
import { Badge } from '../../ui'
import { REVIEW } from '../../ui/status'
import { TRIP_STATUS } from './labels'

export function TripBadges({ trip }: { trip: Trip }) {
  const review = REVIEW[trip.review_status]
  const errors = trip.issues.filter((i) => i.severity === 'ERROR').length
  const warnings = trip.issues.filter((i) => i.severity === 'WARNING').length
  return (
    <div className="flex flex-wrap gap-1">
      {trip.pending_upload_phases.length > 0 && <Badge tone="neutral">사진 전송 대기</Badge>}
      {trip.status !== 'COMPLETED' && <Badge tone={trip.status === 'CANCELLED' ? 'neutral' : 'info'}>{TRIP_STATUS[trip.status]}</Badge>}
      <Badge tone={review.tone}>{review.label}</Badge>
      {errors > 0 && <Badge tone="danger">오류 {errors}</Badge>}
      {warnings > 0 && <Badge tone="warning">경고 {warnings}</Badge>}
    </div>
  )
}
