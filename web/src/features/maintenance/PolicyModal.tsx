import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { api, unwrap, type Schemas } from '../../api/client'
import { Button, ErrorNote, Input, Loading, Modal, Table, type Column } from '../../ui'
import { MAINTENANCE_KIND_LABEL, MAINTENANCE_KINDS } from '../admin/shared'

type Policy = Schemas['MaintenancePolicy']
type Kind = Schemas['MaintenanceKind']

/** 현대 마이카의 소모품 교환주기를 따랐다. 타이어는 차종마다 달라 비워 둔다 */
const SUGGESTED: Partial<Record<Kind, number>> = { ENGINE_OIL: 10000, AIR_CLEANER: 40000, CABIN_FILTER: 15000, BRAKE_OIL: 40000 }

const summary = (policy: Policy) => policy.items.map((i) => MAINTENANCE_KIND_LABEL[i.kind]).join(' · ')

/** initialModel이 있으면 그 차종의 설정 화면으로 바로 들어간다 */
export function PolicyModal({ initialModel, onClose, onSaved }: { initialModel?: string; onClose: () => void; onSaved: (message: string) => void }) {
  const [model, setModel] = useState<string | null>(initialModel ?? null)
  const policies = useQuery({ queryKey: ['maintenance-policies'], queryFn: () => unwrap(api.GET('/v1/admin/maintenance/policies')) })
  const policy = policies.data?.find((p) => p.model === model)

  if (model && policy) {
    return <PolicyEditor policy={policy} onBack={initialModel ? undefined : () => setModel(null)} onClose={onClose} onSaved={onSaved} />
  }

  const columns: Column<Policy>[] = [
    { key: 'model', header: '차종', render: (p) => <span className="font-semibold text-title">{p.model}</span> },
    { key: 'count', header: '차량', align: 'right', render: (p) => `${p.vehicle_count}대` },
    { key: 'items', header: '관리 항목', render: (p) => (p.items.length ? summary(p) : <span className="text-muted">미설정</span>) },
    { key: 'edit', header: '', align: 'right', render: (p) => <Button onClick={() => setModel(p.model)}>설정</Button> },
  ]
  return (
    <Modal wide title="정비 정책" onClose={onClose} footer={<Button onClick={onClose}>닫기</Button>}>
      {policies.isPending ? <Loading /> : policies.isError ? <ErrorNote error={policies.error} onRetry={() => void policies.refetch()} />
        : <Table columns={columns} rows={policies.data} rowKey={(p) => p.model} empty="등록된 법인차량이 없습니다" />}
    </Modal>
  )
}

function PolicyEditor({ policy, onBack, onClose, onSaved }: { policy: Policy; onBack?: () => void; onClose: () => void; onSaved: (message: string) => void }) {
  const queryClient = useQueryClient()
  const [values, setValues] = useState<Partial<Record<Kind, string>>>(() =>
    Object.fromEntries(policy.items.map((i) => [i.kind, String(i.interval_km)])),
  )
  const [error, setError] = useState<string | null>(null)

  const mutation = useMutation({
    mutationFn: (items: { kind: Kind; interval_km: number }[]) =>
      unwrap(api.PUT('/v1/admin/maintenance/policies', { body: { model: policy.model, items } })),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['maintenance'] })
      void queryClient.invalidateQueries({ queryKey: ['maintenance-policies'] })
      onSaved(`${policy.model} 정비 정책을 저장했습니다`)
    },
  })

  const toggle = (kind: Kind, on: boolean) =>
    setValues((prev) => {
      const next = { ...prev }
      if (on) next[kind] = SUGGESTED[kind] != null ? String(SUGGESTED[kind]) : ''
      else delete next[kind]
      return next
    })

  const submit = (e: FormEvent) => {
    e.preventDefault()
    const items: { kind: Kind; interval_km: number }[] = []
    for (const kind of MAINTENANCE_KINDS) {
      const raw = values[kind]
      if (raw === undefined) continue
      const km = Number(raw)
      if (!Number.isInteger(km) || km < 1) {
        setError(`${MAINTENANCE_KIND_LABEL[kind]} 주기는 1 이상의 정수 km로 입력하세요`)
        return
      }
      items.push({ kind, interval_km: km })
    }
    setError(null)
    mutation.mutate(items)
  }

  return (
    <Modal
      title={`${policy.model} 정비 정책`}
      onClose={() => { if (!mutation.isPending) onClose() }}
      footer={
        <>
          {onBack && <Button disabled={mutation.isPending} onClick={onBack}>목록</Button>}
          <Button disabled={mutation.isPending} onClick={onClose}>취소</Button>
          <Button type="submit" form="policy-form" variant="primary" disabled={mutation.isPending}>{mutation.isPending ? '저장 중...' : '저장'}</Button>
        </>
      }
    >
      <form id="policy-form" onSubmit={submit} className="flex flex-col gap-3">
        <p className="text-control text-muted">이 차종 {policy.vehicle_count}대에 관리할 소모품과 교환주기를 정합니다.</p>
        {MAINTENANCE_KINDS.map((kind) => {
          const on = values[kind] !== undefined
          return (
            <div key={kind} className="flex items-center gap-3">
              <label className="inline-flex w-44 shrink-0 cursor-pointer items-center gap-2 text-label text-title">
                <input type="checkbox" checked={on} onChange={(e) => toggle(kind, e.target.checked)} className="size-4 accent-brand" />
                {MAINTENANCE_KIND_LABEL[kind]}
              </label>
              <Input type="number" min={1} step={1} inputMode="numeric" aria-label={`${MAINTENANCE_KIND_LABEL[kind]} 교환주기 (km)`} placeholder="교환주기 (km)"
                disabled={!on} value={values[kind] ?? ''} onChange={(e) => setValues((prev) => ({ ...prev, [kind]: e.target.value }))} />
              <span className="text-control text-muted">km</span>
            </div>
          )
        })}
        {error && <p role="alert" className="text-control text-danger-fg">{error}</p>}
        {mutation.isError && <ErrorNote error={mutation.error} />}
      </form>
    </Modal>
  )
}
