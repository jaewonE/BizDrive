import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api, unwrap } from '../../api/client'
import { Badge, Button, Field, Input, Modal } from '../../ui'
import { Notice } from './Notice'
import { LIVE, RESERVATIONS, fetchLatest, isVersionConflict, reservationState, vehicleLabel, type Reservation } from './queries'
import { stamp } from './time'

export function DetailModal({ reservation, meId, admin, cancelFirst, onClose, onEdit, onDone }: {
  reservation: Reservation; meId: string; admin: boolean; cancelFirst: boolean
  onClose: () => void; onEdit: (reservation: Reservation) => void; onDone: (message: string) => void
}) {
  const queryClient = useQueryClient()
  const [current, setCurrent] = useState(reservation)
  const [cancelling, setCancelling] = useState(cancelFirst)
  const [reason, setReason] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  // 창을 열어 둔 사이 시작·종료 시각이 지나 출발 대기·미이용으로 바뀌는 것을 따라간다
  const live = useQuery({ queryKey: [...RESERVATIONS, 'one', current.id], queryFn: () => fetchLatest(current), ...LIVE })
  const liveUseState = live.data?.id === current.id ? live.data.use_state : current.use_state

  const mine = current.employee.id === meId
  const active = current.status === 'CONFIRMED'
  const needReason = admin

  const cancel = useMutation({
    mutationFn: () => unwrap(api.POST('/v1/reservations/{reservation_id}/cancel', {
      params: { path: { reservation_id: current.id } },
      body: { version: current.version, reason: reason.trim() || null },
    })),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: RESERVATIONS })
      onDone('예약을 취소했습니다')
    },
    onError: async (e) => {
      setError(e instanceof Error ? e.message : '요청을 처리하지 못했습니다')
      if (!isVersionConflict(e)) return
      void queryClient.invalidateQueries({ queryKey: RESERVATIONS })
      const latest = await fetchLatest(current).catch(() => null)
      if (!latest) { onDone('예약이 바뀌어 목록을 다시 불러왔습니다'); return }
      setCurrent(latest)
      setCancelling(false)
      setNotice(latest.status === 'CANCELLED' ? '이미 취소된 예약입니다' : '최신 내용을 다시 불러왔습니다. 확인하고 다시 취소하세요')
    },
  })

  const rows: [string, string][] = [
    ['차량', vehicleLabel(current.vehicle)],
    ['예약자', `${current.employee.department} ${current.employee.name}`],
    ['시간', `${stamp(current.starts_at)} ~ ${stamp(current.ends_at)}`],
    ['목적', current.purpose || '-'],
  ]
  if (current.status === 'CONFIRMED') rows.push(['상태', reservationState({ ...current, use_state: liveUseState }).label])
  if (current.cancel_reason) rows.push(['취소 사유', current.cancel_reason])

  return (
    <Modal title="예약 정보" onClose={onClose}
      footer={cancelling ? (
        <>
          <Button onClick={() => setCancelling(false)}>돌아가기</Button>
          <Button variant="danger" disabled={cancel.isPending || (needReason && !reason.trim())} onClick={() => { setError(null); cancel.mutate() }}>
            {cancel.isPending ? '취소 중' : '취소 확정'}
          </Button>
        </>
      ) : (
        <>
          <Button onClick={onClose}>닫기</Button>
          {active && (mine || admin) && <Button onClick={() => onEdit(current)}>변경</Button>}
          {active && (mine || admin) && <Button variant="danger" onClick={() => setCancelling(true)}>예약 취소</Button>}
        </>
      )}>
      <div className="flex flex-col gap-4">
        {notice && <Notice tone="warning">{notice}</Notice>}
        <dl className="grid grid-cols-[5rem_1fr] gap-x-3 gap-y-2 text-label">
          {rows.map(([label, value]) => (
            <div key={label} className="contents"><dt className="text-muted">{label}</dt><dd className="break-words text-body">{value}</dd></div>
          ))}
          <dt className="text-muted">상태</dt>
          <dd><Badge tone={active ? 'success' : 'neutral'}>{active ? '예약' : '취소됨'}</Badge></dd>
        </dl>
        {cancelling && (
          <div className="flex flex-col gap-3">
            <p className="text-label text-title">이 예약을 취소할까요?</p>
            {needReason && <Field label="취소 사유 (필수)">{(id) => <Input id={id} value={reason} maxLength={200} autoFocus onChange={(e) => setReason(e.target.value)} />}</Field>}
          </div>
        )}
        {error && <p role="alert" className="rounded-control bg-danger-bg px-4 py-3 text-control text-danger-fg">{error}</p>}
      </div>
    </Modal>
  )
}
