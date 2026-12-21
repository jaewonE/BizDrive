import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { ApiError, api, unwrap, type Schemas } from '../../api/client'
import { formatNumber } from '../../lib/format'
import { Button, Field, Input, Panel, Select } from '../../ui'
import { ProjectPicker } from '../master/ProjectPicker'
import { useExpenseCategories, type Project } from '../master/queries'
import { ODO_SOURCE, fromLocalInput, toLocalInput } from './labels'
import { currentPhoto, type TripDetail } from './queries'

const WORK_TYPES = ['외근', '국내출장', '해외출장', '본사'] as const
const MONEY = [['fuel_cost', '유류비'], ['toll', '통행료'], ['parking', '주차비'], ['per_diem', '일비'], ['holiday_work', '휴일근무'], ['etc_amount', '기타 금액']] as const

type Draft = Record<string, string>
const digits = (v: string) => v.replace(/\D/g, '')
const toNumber = (v: string) => (v === '' ? null : Number(v))
const text = (v: unknown) => (v == null ? '' : String(v))

function serverDraft(trip: TripDetail): Draft {
  const e = trip.expense
  return {
    dep: text(trip.departure_odo_km), arr: text(trip.arrival_odo_km),
    started: toLocalInput(trip.started_at), ended: toLocalInput(trip.ended_at),
    origin: text(trip.origin), destination: text(trip.destination), waypoints: trip.waypoints.join(', '),
    project: trip.project?.id ?? '', doc: text(trip.document_no),
    work_type: text(e?.work_type), account: text(e?.account), sub_account: text(e?.sub_account), client_name: text(e?.client_name), note: text(e?.note),
    ...Object.fromEntries(MONEY.map(([k]) => [k, text(e?.[k])])),
  }
}

export function ValuesPanel({ trip, report, onDirty }: { trip: TripDetail; report: (e: unknown) => void; onDirty: (dirty: boolean) => void }) {
  const qc = useQueryClient()
  const categories = useExpenseCategories()
  const base = serverDraft(trip)
  const [draft, setDraft] = useState<Draft>({})
  const editVersion = useRef<number | null>(null)
  const [pickedProject, setPickedProject] = useState<Project | null>(null)
  const [saved, setSaved] = useState(false)

  const value = (key: string) => draft[key] ?? base[key]
  const edit = (key: string, v: string) => {
    if (Object.keys(draft).length === 0) editVersion.current = trip.version
    setSaved(false)
    setDraft((d) => (v === base[key] ? Object.fromEntries(Object.entries(d).filter(([k]) => k !== key)) : { ...d, [key]: v }))
  }
  const changeAccount = (nextAccount: string) => {
    if (Object.keys(draft).length === 0) editVersion.current = trip.version
    setSaved(false)
    setDraft((d) => {
      const next = { ...d }
      if (nextAccount === base.account) delete next.account
      else next.account = nextAccount
      if ('' === base.sub_account) delete next.sub_account
      else next.sub_account = ''
      return next
    })
  }
  const changeProject = (next: Project | null) => {
    setPickedProject(next)
    edit('project', next?.id ?? '')
  }

  const currentProject: Project | null = 'project' in draft ? pickedProject : (trip.project ?? null)
  const currentAccount = value('account')
  const currentSubAccount = value('sub_account')
  const categoryList = categories.data ?? []
  const selectedCategory = categoryList.find((c) => c.account === currentAccount)
  const subAccounts = selectedCategory?.sub_accounts ?? []
  const hasLegacyAccount = currentAccount !== '' && !categoryList.some((c) => c.account === currentAccount)
  const hasLegacySubAccount = currentSubAccount !== '' && !subAccounts.includes(currentSubAccount)

  const dirtyKeys = Object.keys(draft)
  useEffect(() => onDirty(dirtyKeys.length > 0), [dirtyKeys.length, onDirty])

  const personal = trip.vehicle.kind === 'PERSONAL'
  const hasArrival = currentPhoto(trip, 'ARRIVAL') != null
  const locked = trip.status === 'CANCELLED'
  const dep = currentPhoto(trip, 'DEPARTURE')
  const arr = currentPhoto(trip, 'ARRIVAL')

  const refresh = () => { qc.invalidateQueries({ queryKey: ['trip', trip.id] }); qc.invalidateQueries({ queryKey: ['trips'] }); qc.invalidateQueries({ queryKey: ['logs', trip.id] }) }

  const save = useMutation({
    mutationFn: async (override?: Draft) => {
      const d = override ?? draft
      const tripBody: Partial<Schemas['TripUpdate']> = {}
      if ('dep' in d) tripBody.departure_odo_km = toNumber(d.dep)
      if ('arr' in d) tripBody.arrival_odo_km = toNumber(d.arr)
      if ('started' in d && d.started) tripBody.started_at = fromLocalInput(d.started)!
      if ('ended' in d) tripBody.ended_at = fromLocalInput(d.ended)
      if ('origin' in d) tripBody.origin = d.origin || null
      if ('destination' in d) tripBody.destination = d.destination || null
      if ('waypoints' in d) tripBody.waypoints = d.waypoints.split(',').map((s) => s.trim()).filter(Boolean)
      if ('project' in d) tripBody.project_id = d.project || null
      if ('doc' in d) tripBody.document_no = d.doc || null

      const expense: Schemas['Expense'] = {}
      if ('account' in d) {
        expense.account = d.account || null
        expense.sub_account = (d.sub_account ?? '') || null
      } else if ('sub_account' in d) {
        expense.sub_account = d.sub_account || null
      }
      for (const [k] of MONEY) if (k in d) expense[k] = toNumber(d[k])
      if ('note' in d) expense.note = d.note || null
      if ('client_name' in d) expense.client_name = d.client_name || null
      if ('work_type' in d) expense.work_type = (d.work_type || null) as Schemas['Expense']['work_type']

      let version = Object.keys(draft).length > 0 ? (editVersion.current ?? trip.version) : trip.version
      if (Object.keys(tripBody).length > 0) version = (await unwrap(api.PATCH('/v1/trips/{trip_id}', { params: { path: { trip_id: trip.id } }, body: { version, ...tripBody } }))).version
      if (Object.keys(expense).length > 0) {
        await unwrap(api.PATCH('/v1/trips/{trip_id}/expense', {
          params: { path: { trip_id: trip.id } },
          body: { version, ...expense },
        }))
      }
    },
    onSuccess: () => { editVersion.current = null; setDraft({}); setPickedProject(null); setSaved(true); refresh() },
    onError: (e) => {
      if (e instanceof ApiError && e.code === 'VERSION_CONFLICT') editVersion.current = null
      refresh(); report(e)
    },
  })

  const odoRow = (label: string, key: 'dep' | 'arr', photo: typeof dep, serverFinal: number | null, source: Schemas['Trip']['departure_odo_source'], disabled: boolean) => {
    const ai = photo?.ai_value_km ?? null
    const differs = ai !== serverFinal && !(ai == null && serverFinal == null)
    const suggestion = photo?.suggested_km ?? null
    const canSuggest = suggestion != null && serverFinal == null && !(key in draft) && !disabled
    return (
      <>
        <div className="self-center text-label font-medium text-title">{label}</div>
        <div className="self-center text-label tabular-nums">{ai == null ? '-' : `${formatNumber(ai)} km`}</div>
        <div className={`flex flex-col gap-1 rounded-control p-1 ${differs && serverFinal != null ? 'bg-warning-bg' : ''}`}>
          <div className="flex items-center gap-2">
            <Input aria-label={`${label} 최종값`} inputMode="numeric" className="tabular-nums" disabled={disabled} placeholder="-" value={value(key)} onChange={(e) => edit(key, digits(e.target.value))} />
            <span className="text-control text-muted">km</span>
          </div>
          {differs && serverFinal != null && <span className="px-1 text-control text-warning-fg">AI 값과 다릅니다{source ? ` · ${ODO_SOURCE[source]}` : ''}</span>}
          {!differs && serverFinal != null && source && <span className="px-1 text-control text-muted">{ODO_SOURCE[source]}</span>}
          {canSuggest && (
            <div className="px-1">
              <Button disabled={save.isPending} onClick={() => save.mutate({ [key]: String(suggestion) })}>제안 적용 {formatNumber(suggestion)} km</Button>
            </div>
          )}
        </div>
      </>
    )
  }

  const money = (k: (typeof MONEY)[number][0], label: string) => (
    <Field key={k} label={label}>{(id) => <Input id={id} inputMode="numeric" className="tabular-nums" disabled={locked} placeholder="-" value={value(k)} onChange={(e) => edit(k, digits(e.target.value))} />}</Field>
  )

  return (
    <Panel title="값" actions={<Button variant="primary" disabled={dirtyKeys.length === 0 || save.isPending || locked} onClick={() => save.mutate(undefined)}>{save.isPending ? '저장 중' : '저장'}</Button>}>
      {trip.review_status === 'CONFIRMED' && <p className="mb-4 text-control text-muted">확인된 기록입니다. 저장하면 미확인으로 돌아갑니다.</p>}
      <div className="mb-6 grid grid-cols-[4.5rem_minmax(0,1fr)_minmax(0,1.4fr)] gap-x-3 gap-y-3">
        <div className="text-control font-semibold text-title">항목</div>
        <div className="text-control font-semibold text-title">최초 AI값</div>
        <div className="text-control font-semibold text-title">최종값</div>
        {odoRow('출발 ODO', 'dep', dep, trip.departure_odo_km, trip.departure_odo_source, locked)}
        {odoRow('도착 ODO', 'arr', arr, trip.arrival_odo_km, trip.arrival_odo_source, locked || !hasArrival)}
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <Field label="출발 일시">{(id) => <Input id={id} type="datetime-local" disabled={locked} value={value('started')} onChange={(e) => edit('started', e.target.value)} />}</Field>
        <Field label="도착 일시">{(id) => <Input id={id} type="datetime-local" disabled={locked || !hasArrival} value={value('ended')} onChange={(e) => edit('ended', e.target.value)} />}</Field>
        <Field label="출발지">{(id) => <Input id={id} disabled={locked} placeholder="-" value={value('origin')} onChange={(e) => edit('origin', e.target.value)} />}</Field>
        <Field label="목적지">{(id) => <Input id={id} disabled={locked} placeholder="-" value={value('destination')} onChange={(e) => edit('destination', e.target.value)} />}</Field>
        <Field label="경유지 (쉼표로 구분)" className="sm:col-span-2">{(id) => <Input id={id} disabled={locked} placeholder="-" value={value('waypoints')} onChange={(e) => edit('waypoints', e.target.value)} />}</Field>
        {trip.route_check != null && (
          <div className={`sm:col-span-2 rounded-control px-3 py-2 text-control ${trip.route_check.status === 'FAILED' ? 'bg-warning-bg text-warning-fg' : 'border border-blue-200 bg-soft text-body'}`}>
            {trip.route_check.status === 'PENDING' && <p className="text-muted">지도 거리 확인 중</p>}
            {trip.route_check.status === 'OK' && (
              <>
                <p className="font-medium text-title tabular-nums">
                  지도 거리(편도) {trip.route_check.route_km == null ? '-' : `${trip.route_check.route_km.toLocaleString('ko-KR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })} km`} · 계기판 {trip.distance_km == null ? '-' : `${formatNumber(trip.distance_km)} km`}
                </p>
                {(trip.route_check.origin_label || trip.route_check.destination_label) && (
                  <p className="mt-0.5 text-control text-muted">
                    지도에서 찾은 위치: {trip.route_check.origin_label ?? '-'} → {trip.route_check.destination_label ?? '-'}
                  </p>
                )}
              </>
            )}
            {trip.route_check.status === 'FAILED' && <p>{trip.route_check.message ?? '지도 거리를 확인하지 못했습니다'}</p>}
          </div>
        )}
        <Field label="프로젝트">
          {(id) => <ProjectPicker id={id} disabled={locked} value={currentProject} onChange={changeProject} />}
        </Field>
        {personal && <Field label="업무 문서번호">{(id) => <Input id={id} disabled={locked} placeholder="-" value={value('doc')} onChange={(e) => edit('doc', e.target.value)} />}</Field>}
      </div>

      {personal && (
        <>
          <h3 className="mb-3 mt-6 text-sub">경비</h3>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
            <Field label="계정">
              {(id) => (
                <Select id={id} disabled={locked} value={currentAccount} onChange={(e) => changeAccount(e.target.value)}>
                  <option value="">계정 선택</option>
                  {hasLegacyAccount && <option value={currentAccount}>{currentAccount}</option>}
                  {categoryList.map((c) => <option key={c.account} value={c.account}>{c.account}</option>)}
                </Select>
              )}
            </Field>
            <Field label="세부계정">
              {(id) => (
                <Select id={id} disabled={locked || (subAccounts.length === 0 && !hasLegacySubAccount)} value={currentSubAccount} onChange={(e) => edit('sub_account', e.target.value)}>
                  <option value="">{subAccounts.length === 0 ? '해당 없음' : '세부계정 선택'}</option>
                  {hasLegacySubAccount && <option value={currentSubAccount}>{currentSubAccount}</option>}
                  {subAccounts.map((sub) => <option key={sub} value={sub}>{sub}</option>)}
                </Select>
              )}
            </Field>
            <Field label="근무 구분">{(id) => <Select id={id} disabled={locked} value={value('work_type')} onChange={(e) => edit('work_type', e.target.value)}><option value="">-</option>{WORK_TYPES.map((a) => <option key={a}>{a}</option>)}</Select>}</Field>
            <Field label="거래처">{(id) => <Input id={id} disabled={locked} placeholder="-" value={value('client_name')} onChange={(e) => edit('client_name', e.target.value)} />}</Field>
            {MONEY.map(([k, label]) => money(k, `${label} (원)`))}
            <Field label="비고" className="sm:col-span-2 xl:col-span-3">{(id) => <Input id={id} disabled={locked} placeholder="-" value={value('note')} onChange={(e) => edit('note', e.target.value)} />}</Field>
          </div>
          {categories.isError && <p role="alert" className="mt-3 text-control text-danger-fg">{categories.error.message}</p>}
        </>
      )}
      {saved && !save.isPending && <p role="status" className="mt-4 text-control text-success-fg">저장했습니다</p>}
    </Panel>
  )
}
