import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api, unwrap, type Schemas } from '../../api/client'
import { ProjectPicker } from '../../features/master/ProjectPicker'
import { useExpenseCategories, type Project } from '../../features/master/queries'
import { isVersionConflict } from '../../features/reservations/queries'
import { EMPTY, formatDate, formatKm } from '../../lib/format'
import { Button, Field, Input, Modal, Select } from '../../ui'

type Trip = Schemas['Trip']
type Expense = Schemas['Expense']

const WORK_TYPES = ['외근', '국내출장', '해외출장', '본사'] as const
const AMOUNTS = [
  ['fuel_cost', '유류비'], ['toll', '통행료'], ['parking', '주차비'], ['per_diem', '일비'], ['holiday_work', '휴일근무'], ['etc_amount', '기타 금액'],
] as const
type AmountKey = (typeof AMOUNTS)[number][0]

type Fields = {
  account: string; sub_account: string; work_type: string; client_name: string; note: string
  project: Project | null; document_no: string
} & Record<AmountKey, string>

const text = (value: number | string | null | undefined) => (value == null ? '' : String(value))

function toFields(trip: Trip): Fields {
  const e = trip.expense
  return {
    account: e?.account ?? '', sub_account: e?.sub_account ?? '', work_type: e?.work_type ?? '', client_name: e?.client_name ?? '', note: e?.note ?? '',
    project: trip.project ?? null, document_no: trip.document_no ?? '',
    fuel_cost: text(e?.fuel_cost), toll: text(e?.toll), parking: text(e?.parking), per_diem: text(e?.per_diem), holiday_work: text(e?.holiday_work), etc_amount: text(e?.etc_amount),
  }
}

const parseAmount = (value: string) => (value.trim() === '' ? null : Number(value))
const validAmount = (value: string) => { const n = parseAmount(value); return n === null || (Number.isInteger(n) && n >= 0) }

export function ExpenseModal({ trip, onClose, onSaved }: { trip: Trip; onClose: () => void; onSaved: () => void }) {
  const queryClient = useQueryClient()
  const [base, setBase] = useState(trip)
  const [fields, setFields] = useState(() => toFields(trip))
  const [errors, setErrors] = useState<Partial<Record<AmountKey, string>>>({})
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const categories = useExpenseCategories()
  const set = (patch: Partial<Fields>) => setFields((current) => ({ ...current, ...patch }))
  const locked = base.review_status === 'CONFIRMED'

  const categoryList = categories.data ?? []
  const selectedCategory = categoryList.find((c) => c.account === fields.account)
  const subAccounts = selectedCategory?.sub_accounts ?? []
  const hasLegacyAccount = fields.account !== '' && !categoryList.some((c) => c.account === fields.account)
  const hasLegacySubAccount = fields.sub_account !== '' && !subAccounts.includes(fields.sub_account)

  const save = useMutation({
    mutationFn: async () => {
      const before = toFields(base)
      let version = base.version
      if ((fields.project?.id ?? '') !== (before.project?.id ?? '') || fields.document_no !== before.document_no) {
        const updated = await unwrap(api.PATCH('/v1/trips/{trip_id}', {
          params: { path: { trip_id: base.id } },
          body: { version, project_id: fields.project?.id ?? null, document_no: fields.document_no.trim() || null },
        }))
        version = updated.version
      }
      const changed = (['account', 'sub_account', 'work_type', 'client_name', 'note', ...AMOUNTS.map(([key]) => key)] as const).some((key) => fields[key] !== before[key])
      if (changed) {
        const expense: Expense = {
          work_type: (fields.work_type || null) as Expense['work_type'],
          client_name: fields.client_name.trim() || null,
          note: fields.note.trim() || null,
          fuel_cost: parseAmount(fields.fuel_cost), toll: parseAmount(fields.toll), parking: parseAmount(fields.parking),
          per_diem: parseAmount(fields.per_diem), holiday_work: parseAmount(fields.holiday_work), etc_amount: parseAmount(fields.etc_amount),
        }
        if (fields.account !== before.account) {
          expense.account = fields.account || null
          expense.sub_account = fields.sub_account || null
        } else if (fields.sub_account !== before.sub_account) {
          expense.sub_account = fields.sub_account || null
        }
        await unwrap(api.PATCH('/v1/trips/{trip_id}/expense', {
          params: { path: { trip_id: base.id } },
          body: { ...expense, version },
        }))
      }
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['trips'] })
      onSaved()
    },
    onError: async (e) => {
      setNotice(null)
      setError(e instanceof Error ? e.message : '요청을 처리하지 못했습니다')
      void queryClient.invalidateQueries({ queryKey: ['trips'] })
      if (!isVersionConflict(e)) return
      const latest = await unwrap(api.GET('/v1/trips/{trip_id}', { params: { path: { trip_id: base.id } } })).catch(() => null)
      if (!latest) return
      setBase(latest)
      setFields(toFields(latest))
      setNotice('최신 값을 다시 불러왔습니다. 확인하고 다시 저장하세요')
    },
  })

  const submit = () => {
    setError(null)
    const found: typeof errors = {}
    for (const [key] of AMOUNTS) if (!validAmount(fields[key])) found[key] = '0 이상의 정수만 입력하세요'
    setErrors(found)
    if (Object.keys(found).length === 0) save.mutate()
  }

  return (
    <Modal wide title={`${formatDate(base.started_at)} 정산 항목`} onClose={onClose}
      footer={<>
        <Button onClick={onClose}>닫기</Button>
        {!locked && <Button variant="primary" disabled={save.isPending} onClick={submit}>{save.isPending ? '저장 중' : '저장'}</Button>}
      </>}>
      <form className="flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); if (!locked) submit() }}>
        <p className="text-control text-muted tabular-nums">
          {base.origin ?? EMPTY} → {base.destination ?? EMPTY} · {formatKm(base.distance_km)}
        </p>
        {locked && <p role="status" className="rounded-control bg-warning-bg px-4 py-3 text-control text-warning-fg">확인된 기록은 수정할 수 없습니다</p>}
        {notice && <p role="status" className="rounded-control bg-warning-bg px-4 py-3 text-control text-warning-fg">{notice}</p>}
        <fieldset disabled={locked || save.isPending} className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Field label="계정">{(id) => (
            <Select id={id} value={fields.account} onChange={(e) => set({ account: e.target.value, sub_account: '' })}>
              <option value="">계정 선택</option>
              {hasLegacyAccount && <option value={fields.account}>{fields.account}</option>}
              {categoryList.map((c) => <option key={c.account} value={c.account}>{c.account}</option>)}
            </Select>
          )}</Field>
          <Field label="세부계정">{(id) => (
            <Select id={id} disabled={locked || save.isPending || (subAccounts.length === 0 && !hasLegacySubAccount)} value={fields.sub_account} onChange={(e) => set({ sub_account: e.target.value })}>
              <option value="">{subAccounts.length === 0 ? '해당 없음' : '세부계정 선택'}</option>
              {hasLegacySubAccount && <option value={fields.sub_account}>{fields.sub_account}</option>}
              {subAccounts.map((sub) => <option key={sub} value={sub}>{sub}</option>)}
            </Select>
          )}</Field>
          <Field label="외근/출장">{(id) => (
            <Select id={id} value={fields.work_type} onChange={(e) => set({ work_type: e.target.value })}>
              <option value="">선택 안 함</option>
              {WORK_TYPES.map((w) => <option key={w}>{w}</option>)}
            </Select>
          )}</Field>
          <Field label="업체명">{(id) => <Input id={id} value={fields.client_name} onChange={(e) => set({ client_name: e.target.value })} />}</Field>
          {AMOUNTS.map(([key, label]) => (
            <Field key={key} label={`${label} (원)`} error={errors[key]}>{(id) => (
              <Input id={id} type="number" inputMode="numeric" min={0} step={1} aria-invalid={!!errors[key]} className="text-right tabular-nums"
                value={fields[key]} onChange={(e) => set({ [key]: e.target.value })} />
            )}</Field>
          ))}
          <Field label="프로젝트">{(id) => (
            <ProjectPicker id={id} disabled={locked || save.isPending} value={fields.project} onChange={(project) => set({ project })} />
          )}</Field>
          <Field label="문서번호">{(id) => <Input id={id} value={fields.document_no} onChange={(e) => set({ document_no: e.target.value })} />}</Field>
          <Field label="적요" className="sm:col-span-2">{(id) => <Input id={id} value={fields.note} onChange={(e) => set({ note: e.target.value })} />}</Field>
        </fieldset>
        {categories.isError && <p role="alert" className="text-control text-danger-fg">{categories.error.message}</p>}
        {error && <p role="alert" className="rounded-control bg-danger-bg px-4 py-3 text-control text-danger-fg">{error}</p>}
      </form>
    </Modal>
  )
}
