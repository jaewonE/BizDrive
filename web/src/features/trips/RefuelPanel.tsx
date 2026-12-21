import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { ApiError, api, unwrap, type Schemas } from '../../api/client'
import { formatNumber, formatWon } from '../../lib/format'
import { Button, ErrorNote, Field, Input, Modal, Panel, Photo, Select } from '../../ui'
import { ANALYSIS, CARD } from '../../ui/status'
import { Badge } from '../../ui'
import type { TripDetail } from './queries'

function RefuelRow({ refuel, version, locked, report }: { refuel: Schemas['Refuel']; version: number; locked: boolean; report: (e: unknown) => void }) {
  const qc = useQueryClient()
  const [liters, setLiters] = useState<string | null>(null)
  const [amount, setAmount] = useState<string | null>(null)
  const [card, setCard] = useState<string | null>(null)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const dirty = liters !== null || amount !== null || card !== null
  const editVersion = useRef<number | null>(null)
  const beginEdit = () => { if (!dirty) editVersion.current = version }
  const refresh = () => { qc.invalidateQueries({ queryKey: ['trip', refuel.trip_id] }); qc.invalidateQueries({ queryKey: ['trips'] }); qc.invalidateQueries({ queryKey: ['logs', refuel.trip_id] }) }

  const save = useMutation({
    mutationFn: () => {
      const body: Schemas['RefuelValues'] & { version: number } = { version: editVersion.current ?? version }
      if (liters !== null) body.liters = liters === '' ? null : Number(liters)
      if (amount !== null) body.amount = amount === '' ? null : Number(amount)
      if (card !== null) body.card_type = (card || null) as Schemas['CardType'] | null
      return unwrap(api.PATCH('/v1/refuels/{refuel_id}', { params: { path: { refuel_id: refuel.id } }, body }))
    },
    onSuccess: () => { editVersion.current = null; setLiters(null); setAmount(null); setCard(null); refresh() },
    onError: (e) => {
      if (e instanceof ApiError && e.code === 'VERSION_CONFLICT') editVersion.current = null
      refresh(); report(e)
    },
  })
  const remove = useMutation({
    mutationFn: () => unwrap(api.DELETE('/v1/refuels/{refuel_id}', { params: { path: { refuel_id: refuel.id }, query: { version } } })),
    onSuccess: () => { setConfirmDelete(false); refresh() },
    onError: (e) => { setConfirmDelete(false); refresh(); report(e) },
  })

  const ai = refuel.ai_liters != null || refuel.ai_amount != null
  return (
    <li className="flex flex-col gap-3 border-b border-blue-200 py-4 first:pt-0 last:border-b-0 last:pb-0">
      <div className="flex flex-wrap items-center gap-3">
        {refuel.receipt_url && <Photo url={refuel.receipt_url} alt="영수증" className="size-14" />}
        {refuel.analysis_status && <Badge tone={ANALYSIS[refuel.analysis_status].tone}>{ANALYSIS[refuel.analysis_status].label}</Badge>}
        {ai && <span className="text-control text-muted">AI {refuel.ai_liters != null ? `${formatNumber(refuel.ai_liters)} L` : '-'} / {formatWon(refuel.ai_amount)}</span>}
        {refuel.ai_card_last4 && <span className="text-control text-muted">카드 끝 {refuel.ai_card_last4}</span>}
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <Field label="주유량 (L)">{(id) => <Input id={id} inputMode="decimal" className="tabular-nums" disabled={locked} placeholder={refuel.ai_liters != null ? `AI ${formatNumber(refuel.ai_liters)}` : '-'} value={liters ?? (refuel.liters ?? '')} onChange={(e) => { beginEdit(); setLiters(e.target.value.replace(/[^\d.]/g, '')) }} />}</Field>
        <Field label="금액 (원)">{(id) => <Input id={id} inputMode="numeric" className="tabular-nums" disabled={locked} placeholder={refuel.ai_amount != null ? `AI ${formatNumber(refuel.ai_amount)}` : '-'} value={amount ?? (refuel.amount ?? '')} onChange={(e) => { beginEdit(); setAmount(e.target.value.replace(/\D/g, '')) }} />}</Field>
        <Field label="카드">
          {(id) => (
            <Select id={id} disabled={locked} value={card ?? (refuel.card_type ?? '')} onChange={(e) => { beginEdit(); setCard(e.target.value) }}>
              <option value="">카드 미선택</option>
              {(Object.keys(CARD) as Schemas['CardType'][]).map((c) => <option key={c} value={c}>{CARD[c]}</option>)}
            </Select>
          )}
        </Field>
      </div>
      <div className="flex flex-wrap gap-3">
        <Button disabled={!dirty || save.isPending || locked} onClick={() => save.mutate()}>{save.isPending ? '저장 중' : '주유 저장'}</Button>
        <Button variant="danger" disabled={locked || remove.isPending} onClick={() => setConfirmDelete(true)}>삭제</Button>
      </div>
      {confirmDelete && (
        <Modal title="주유 삭제" onClose={() => setConfirmDelete(false)}
          footer={<><Button onClick={() => setConfirmDelete(false)}>취소</Button><Button variant="danger" disabled={remove.isPending} onClick={() => remove.mutate()}>{remove.isPending ? '삭제 중' : '삭제'}</Button></>}>
          <p>이 주유 기록을 삭제할까요? 엑셀과 집계에서 빠집니다.</p>
          {remove.isError && <div className="mt-3"><ErrorNote error={remove.error} /></div>}
        </Modal>
      )}
    </li>
  )
}

export function RefuelPanel({ trip, report }: { trip: TripDetail; report: (e: unknown) => void }) {
  if (trip.vehicle.kind !== 'CORPORATE' && trip.refuels.length === 0) return null
  return (
    <Panel title="주유">
      {trip.refuels.length === 0 ? <p className="py-4 text-center text-muted">등록된 주유가 없습니다</p> : (
        <ul>{trip.refuels.map((r) => <RefuelRow key={r.id} refuel={r} version={trip.version} locked={trip.status === 'CANCELLED'} report={report} />)}</ul>
      )}
    </Panel>
  )
}
