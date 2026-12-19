import { useQueryClient } from '@tanstack/react-query'
import { Upload, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { API_URL, ApiError, api, sha256Hex, unwrap, uploadOriginal } from '../../api/client'
import { contentType, loadRememberedTrips, parseName, plans, problem, rememberTrip, type ImportRow, type Plan } from '../../features/trips/importPlan'
import { getTrip, useEmployees, useTrips, useVehicles } from '../../features/trips/queries'
import { formatDateTime, formatKm } from '../../lib/format'
import { Badge, Button, Empty, ErrorNote, IconButton, PageTitle, Panel, Photo, Select } from '../../ui'
import { ANALYSIS } from '../../ui/status'

const CONCURRENCY = 3
const MAX_BYTES = 15 * 1024 * 1024
const POLL_MS = 2000
const POLL_LIMIT_MS = 120_000
const PHASE_LABEL: Record<ImportRow['phase'], string> = { idle: '대기', hashing: '확인 중', registering: '등록 중', uploading: '사진 전송 중', analyzing: '판독 중', done: '완료', error: '실패' }

const sortRows = (a: ImportRow, b: ImportRow) => (a.n ?? 1e9) - (b.n ?? 1e9) || (a.k ?? 9) - (b.k ?? 9) || a.file.name.localeCompare(b.file.name, 'ko')
const same = (a: File, b: File) => a.name === b.name && a.size === b.size && a.lastModified === b.lastModified
const message = (e: unknown) => (e instanceof ApiError ? e.message : e instanceof TypeError ? '네트워크 연결을 확인하세요' : e instanceof Error ? e.message : '실패했습니다')

async function pool<T>(items: T[], size: number, fn: (item: T) => Promise<void>) {
  let next = 0
  await Promise.all(Array.from({ length: Math.min(size, items.length) }, async () => { while (next < items.length) await fn(items[next++]) }))
}

export default function Import() {
  const qc = useQueryClient()
  const vehicles = useVehicles('CORPORATE')
  const employees = useEmployees()
  const openTrips = useTrips({ status: 'IN_PROGRESS', vehicle_kind: 'CORPORATE', sort: 'newest', page_size: 100 })
  const [rows, setRows] = useState<ImportRow[]>([])
  const [defaultEmployee, setDefaultEmployee] = useState('')
  const [remembered, setRemembered] = useState(() => loadRememberedTrips(API_URL))
  const [running, setRunning] = useState(false)
  const [dragging, setDragging] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const latest = useRef(rows)
  useEffect(() => { latest.current = rows })
  useEffect(() => () => latest.current.forEach((r) => URL.revokeObjectURL(r.previewUrl)), [])

  const vehicleList = useMemo(() => vehicles.data ?? [], [vehicles.data])
  const open = useMemo(() => openTrips.data?.items ?? [], [openTrips.data])
  const planMap = useMemo(() => plans(rows, vehicleList, open, defaultEmployee, remembered), [rows, vehicleList, open, defaultEmployee, remembered])
  const patch = (key: string, changes: Partial<ImportRow>) => setRows((all) => all.map((r) => (r.key === key ? { ...r, ...changes } : r)))

  function add(list: FileList | File[]) {
    const files = [...list]
    setRows((all) => {
      const added = files.filter((f) => !all.some((r) => same(r.file, f))).map((file): ImportRow => ({
        key: crypto.randomUUID(), file, previewUrl: URL.createObjectURL(file), ...parseName(file.name), photoId: crypto.randomUUID(), tripId: crypto.randomUUID(), phase: 'idle',
      }))
      return [...all, ...added].sort(sortRows)
    })
  }
  function remove(key: string) {
    const row = rows.find((r) => r.key === key)
    if (row) URL.revokeObjectURL(row.previewUrl)
    setRows((all) => all.filter((r) => r.key !== key))
  }

  async function watch(key: string, tripId: string, photoId: string) {
    const until = Date.now() + POLL_LIMIT_MS
    while (Date.now() < until) {
      await new Promise((resolve) => setTimeout(resolve, POLL_MS))
      try {
        const photo = (await getTrip(tripId)).photos.find((p) => p.id === photoId)
        if (photo && (photo.analysis_status === 'RECOGNIZED' || photo.analysis_status === 'NEEDS_CHECK')) {
          patch(key, { phase: 'done', analysis: photo.analysis_status, km: photo.ai_value_km ?? photo.suggested_km })
          return
        }
      } catch { /* 다음 주기에 다시 본다 */ }
    }
    patch(key, { phase: 'done', message: '판독이 늦어지고 있습니다. 상세에서 확인하세요' })
  }

  async function send(row: ImportRow, plan: Plan, starts: Map<string, Promise<string>>) {
    patch(row.key, { phase: 'hashing', message: undefined })
    const vehicle = vehicleList.find((v) => v.id === plan.vehicleId)
    const type = contentType(row.file)
    if (row.file.size > MAX_BYTES) throw new Error('15MB를 넘는 사진은 올릴 수 없습니다')
    const photo = { id: row.photoId, content_type: type, size: row.file.size, sha256: await sha256Hex(row.file) }
    patch(row.key, { phase: 'registering' })
    let result
    if (plan.target === 'new') {
      patch(row.key, { summary: `새 운행 · ${vehicle?.plate_no ?? ''}` })
      result = await unwrap(api.POST('/v1/trips', { body: { id: row.tripId, vehicle_id: plan.vehicleId, started_at: new Date().toISOString(), photo, employee_id: plan.employeeId } }))
      if (row.n != null && row.k === 1) setRemembered(rememberTrip(API_URL, row.n, result.trip.id))
    } else {
      const dep = plan.target.startsWith('row:') ? plan.target.slice(4) : null
      const tripId = dep ? await (starts.get(dep) ?? Promise.resolve(latest.current.find((r) => r.key === dep)?.resultTripId ?? '')) : plan.target.slice(5)
      if (!tripId) throw new Error('연결한 출발 줄이 아직 등록되지 않았습니다')
      const current = await getTrip(tripId)
      patch(row.key, { summary: `도착 추가 · ${current.vehicle.plate_no}` })
      const ended = new Date(Math.max(Date.now(), Date.parse(current.started_at) + 1000)).toISOString()
      result = await unwrap(api.POST('/v1/trips/{trip_id}/arrival', { params: { path: { trip_id: tripId } }, body: { version: current.version, photo, ended_at: ended } }))
    }
    patch(row.key, { phase: 'uploading', resultTripId: result.trip.id })
    await uploadOriginal(result.upload, row.file)
    patch(row.key, { phase: 'analyzing' })
    void watch(row.key, result.trip.id, row.photoId)
    return result.trip.id
  }

  async function run(keys: string[]) {
    const snapshot = latest.current
    const targets = snapshot.filter((r) => keys.includes(r.key))
    const queue = [...targets.filter((r) => planMap.get(r.key)?.target === 'new'), ...targets.filter((r) => planMap.get(r.key)?.target !== 'new')]
    const starts = new Map<string, Promise<string>>()
    const settle = new Map<string, { resolve: (id: string) => void; reject: (e: unknown) => void }>()
    for (const row of queue) {
      if (planMap.get(row.key)?.target !== 'new') continue
      const promise = new Promise<string>((resolve, reject) => settle.set(row.key, { resolve, reject }))
      promise.catch(() => {})
      starts.set(row.key, promise)
    }
    setRunning(true)
    await pool(queue, CONCURRENCY, async (row) => {
      try {
        const id = await send(row, planMap.get(row.key)!, starts)
        settle.get(row.key)?.resolve(id)
      } catch (e) {
        patch(row.key, { phase: 'error', message: message(e) })
        settle.get(row.key)?.reject(e)
      }
    })
    setRunning(false)
    qc.invalidateQueries({ queryKey: ['trips'] })
  }

  const sendable = rows.filter((r) => r.phase === 'idle' && planMap.get(r.key)!.target !== 'skip')
  const blocked = sendable.filter((r) => problem(planMap.get(r.key)!, planMap, rows, open) != null)
  const failed = rows.filter((r) => r.phase === 'error')
  const newRows = rows.filter((r) => r.phase === 'idle' && planMap.get(r.key)!.target === 'new')

  return (
    <>
      <PageTitle actions={
        <>
          {failed.length > 0 && <Button disabled={running} onClick={() => run(failed.map((r) => r.key))}>실패한 {failed.length}건 다시 시도</Button>}
          <Button variant="primary" disabled={running || sendable.length === 0 || blocked.length > 0} onClick={() => run(sendable.map((r) => r.key))}>{running ? '전송 중' : `${sendable.length}건 등록`}</Button>
        </>
      }>사진 일괄 등록</PageTitle>

      <Panel>
        <div
          onDragOver={(e) => { e.preventDefault(); setDragging(true) }} onDragLeave={() => setDragging(false)}
          onDrop={(e) => { e.preventDefault(); setDragging(false); add(e.dataTransfer.files) }}
          className={`flex flex-col items-center justify-center gap-3 rounded-control border border-dashed px-4 py-8 text-center ${dragging ? 'border-accent bg-blue-100' : 'border-blue-300'}`}>
          <Upload size={24} className="text-brand" aria-hidden />
          <p className="text-muted">계기판 사진을 여기에 놓으세요. 파일명 N-1, N-2로 대상을 정합니다</p>
          <Button onClick={() => input.current?.click()}>사진 선택</Button>
          <input ref={input} type="file" multiple accept="image/*,.heic,.heif" className="sr-only" aria-label="사진 파일" onChange={(e) => { if (e.target.files) add(e.target.files); e.target.value = '' }} />
        </div>

        {(vehicles.isError || employees.isError || openTrips.isError) && <div className="mt-4"><ErrorNote error={vehicles.error ?? employees.error ?? openTrips.error} onRetry={() => { void vehicles.refetch(); void employees.refetch(); void openTrips.refetch() }} /></div>}

        {rows.length === 0 ? <Empty>선택한 사진이 없습니다</Empty> : (
          <>
            {newRows.length > 0 && (
              <div className="mt-4 flex flex-wrap items-center gap-3">
                <label htmlFor="default-employee" className="text-label font-medium text-title">새 운행 사용자</label>
                <Select id="default-employee" className="max-w-72" value={defaultEmployee} onChange={(e) => setDefaultEmployee(e.target.value)}>
                  <option value="">줄마다 고르기</option>
                  {employees.data?.map((e) => <option key={e.id} value={e.id}>{e.name} ({e.department})</option>)}
                </Select>
              </div>
            )}
            <ul className="mt-4">
              {rows.map((row) => {
                const plan = planMap.get(row.key)!
                const issue = row.phase === 'idle' ? problem(plan, planMap, rows, open) : null
                const editable = row.phase === 'idle' || row.phase === 'error'
                const status = row.analysis ? ANALYSIS[row.analysis] : null
                return (
                  <li key={row.key} className="grid grid-cols-[3.5rem_minmax(0,1fr)_auto] items-start gap-x-3 gap-y-2 border-b border-blue-200 py-3 last:border-b-0 md:grid-cols-[3.5rem_minmax(0,1.1fr)_minmax(0,2.4fr)_minmax(0,1.3fr)_auto]">
                    <Photo url={row.previewUrl} alt={row.file.name} className="size-14" />
                    <div className="min-w-0">
                      <p className="truncate text-label font-medium text-title" title={row.file.name}>{row.file.name}</p>
                      <p className="text-control text-muted">{(row.file.size / 1024 / 1024).toFixed(1)} MB{row.n != null ? ` · ${row.n}번 ${row.k === 1 ? '출발' : '도착'}` : ''}</p>
                    </div>
                    <div className="col-start-3 row-start-1 md:col-start-5">
                      <IconButton label={`${row.file.name} 빼기`} disabled={running && row.phase !== 'idle' && row.phase !== 'error'} onClick={() => remove(row.key)}><X size={20} /></IconButton>
                    </div>
                    <div className="col-span-3 flex min-w-0 flex-col gap-2 md:col-span-1 md:col-start-3 md:row-start-1">
                      {editable ? (
                        <>
                          <Select aria-label={`${row.file.name} 대상`} value={plan.target} onChange={(e) => patch(row.key, { target: e.target.value })}>
                            <option value="skip">등록하지 않음</option>
                            <option value="new">새 운행 (출발 사진)</option>
                            {rows.some((r) => r.key !== row.key && planMap.get(r.key)?.target === 'new') && (
                              <optgroup label="새 운행에 도착 추가">
                                {rows.filter((r) => r.key !== row.key && planMap.get(r.key)?.target === 'new').map((r) => (
                                  <option key={r.key} value={`row:${r.key}`}>{r.file.name} → {vehicleList.find((v) => v.id === planMap.get(r.key)?.vehicleId)?.plate_no ?? '차량 미정'}</option>
                                ))}
                              </optgroup>
                            )}
                            {open.length > 0 && (
                              <optgroup label="진행 중인 운행에 도착 추가">
                                {open.map((t) => <option key={t.id} value={`trip:${t.id}`}>{t.vehicle.plate_no} · {t.employee.name} · {formatDateTime(t.started_at)}</option>)}
                              </optgroup>
                            )}
                          </Select>
                          {plan.target === 'new' && (
                            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                              <Select aria-label={`${row.file.name} 차량`} value={plan.vehicleId} onChange={(e) => patch(row.key, { vehicleId: e.target.value })}>
                                <option value="">차량 선택</option>
                                {vehicleList.map((v) => <option key={v.id} value={v.id}>{v.plate_no} {v.model}</option>)}
                              </Select>
                              <Select aria-label={`${row.file.name} 사용자`} value={plan.employeeId} onChange={(e) => patch(row.key, { employeeId: e.target.value })}>
                                <option value="">사용자 선택</option>
                                {employees.data?.map((e) => <option key={e.id} value={e.id}>{e.name} ({e.department})</option>)}
                              </Select>
                            </div>
                          )}
                        </>
                      ) : <p className="text-label">{row.summary}</p>}
                    </div>
                    <div className="col-span-3 flex min-w-0 flex-col items-start gap-1 md:col-span-1 md:col-start-4 md:row-start-1">
                      {issue ? <Badge tone="warning">{issue}</Badge>
                        : row.phase === 'idle' ? <Badge tone={plan.target === 'skip' ? 'neutral' : 'info'}>{plan.target === 'skip' ? '건너뜀' : '대기'}</Badge>
                        : row.phase === 'error' ? <Badge tone="danger">실패</Badge>
                        : row.phase === 'done' && status ? <Badge tone={status.tone}>{status.label}</Badge>
                        : <Badge tone="info">{PHASE_LABEL[row.phase]}</Badge>}
                      {row.phase === 'done' && row.analysis && <span className="text-label font-semibold tabular-nums text-title">{formatKm(row.km)}</span>}
                      {row.message && <span role={row.phase === 'error' ? 'alert' : undefined} className={`text-control ${row.phase === 'error' ? 'text-danger-fg' : 'text-muted'}`}>{row.message}</span>}
                      {row.resultTripId && row.phase !== 'error' && <Link to={`/admin/trips/${row.resultTripId}`} className="text-control font-medium text-brand hover:underline">운행 상세</Link>}
                    </div>
                  </li>
                )
              })}
            </ul>
          </>
        )}
      </Panel>
    </>
  )
}
