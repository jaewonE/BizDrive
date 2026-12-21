import { useEffect, useRef, useState } from 'react'
import { Empty } from '../../ui'
import { inUseLabel, vehicleLabel, type Reservation, type ViewFilter, type VehicleTrip, type VehicleWithUsage } from './queries'
import { seoulDay } from '../../lib/format'
import { HOUR_PX, SLOT_MINUTES, minutesFrom, stamp, timeOf } from './time'

const HOURS = Array.from({ length: 24 }, (_, hour) => hour)
const SLOTS = Array.from({ length: (24 * 60) / SLOT_MINUTES }, (_, slot) => slot * SLOT_MINUTES)
const clock = (minutes: number) => `${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`
// 작게 보기는 가로 폭에 맞춰 늘어나되, 이보다 좁아지면 스크롤한다
const COMPACT_MIN_TRACK_PX = 24 * 24
const LABEL = 'sticky left-0 z-20 w-28 shrink-0 bg-soft px-3 py-2 sm:w-52'
const LABEL_COMPACT = 'sticky left-0 z-20 w-24 shrink-0 bg-soft px-2 py-1 sm:w-40'

/** 박스 색 안내. 예약은 파랑(내 예약은 진한 파랑), 출발 대기는 노랑, 미이용은 점선 회색, 운행 중은 초록, 운행 완료는 회색 */
export function TimetableLegend() {
  const chip = (cls: string, text: string) => <span className="inline-flex items-center gap-2 text-control text-muted"><span className={`size-3 rounded-tab border ${cls}`} />{text}</span>
  return (
    <div className="flex flex-wrap gap-4" aria-label="범례">
      {chip(BOX.reserved, '예약')}
      {chip(BOX.waiting, '출발 대기')}
      {chip(BOX.unused, '미이용')}
      {chip(BOX.inUse, '운행 중')}
      {chip(BOX.done, '운행 완료')}
    </div>
  )
}

// 칸 선이 비치지 않게 배경은 모두 불투명한 색으로 둔다
const BOX = {
  reserved: 'border-blue-300 bg-info-bg text-info-fg',
  mine: 'border-brand bg-brand text-white',
  waiting: 'border-warning-fg bg-warning-bg text-warning-fg',
  unused: 'border-dashed border-done-line bg-white text-muted',
  inUse: 'border-success-fg bg-success-bg text-success-fg',
  done: 'border-done-line bg-done-bg text-done-fg',
}
const RESERVATION_HOVER = { reserved: ' hover:bg-blue-200', mine: ' hover:bg-brand-hover', waiting: ' hover:brightness-95', unused: ' hover:bg-soft' }
const STATE_LABEL = { WAITING: '출발 대기', UNUSED: '미이용' }

/** 칸 높이를 다 쓰면 이름과 부가 정보(상태나 시간)를 두 줄로, 반만 쓰면 한 줄로 둔다. 이름이 먼저 보이게 한다 */
function BoxText({ name, sub, full }: { name: string; sub: string | null; full: boolean }) {
  if (full) {
    return (
      <span className="flex min-w-0 flex-col">
        <span className="truncate font-semibold">{name}</span>
        {sub && <span className="truncate text-[12px] font-normal leading-4 tabular-nums">{sub}</span>}
      </span>
    )
  }
  return (
    <span className="flex min-w-0 gap-2">
      <span className="shrink-0 font-semibold">{name}</span>
      {sub && <span className="min-w-0 truncate font-normal tabular-nums">{sub}</span>}
    </span>
  )
}

// 같은 차량에서 예약과 운행이 겹칠 때만 위(예약)와 아래(운행) 두 줄로 나누고, 아니면 칸 높이를 다 쓴다
const BOX_BASE = 'absolute z-10 flex items-center overflow-hidden rounded-tab border text-left'
const LANE = {
  full: 'top-1 bottom-1 px-2 text-control', top: 'top-1 h-6 px-2 text-control', bottom: 'top-[30px] h-6 px-2 text-control',
}
const LANE_COMPACT = {
  full: 'top-0.5 bottom-0.5 px-1 text-[12px] leading-4', top: 'top-0.5 h-5 px-1 text-[12px] leading-4', bottom: 'top-[26px] h-5 px-1 text-[12px] leading-4',
}
// 짧은 예약이나 막 시작한 운행도 세 글자 이름과 '출발 대기'는 읽히게 최소 폭을 둔다
const MIN_BOX_PX = 64
const MIN_BOX_COMPACT_PX = 56

type Span = { start: number; end: number }
const overlaps = (a: Span, list: Span[]) => list.some((b) => a.start < b.end && b.start < a.end)


export function Timetable({ day, vehicles, reservations, trips = [], meId, compact, view = 'ALL', highlightId, onEmpty, onOpen, onOpenTrip }: {
  day: string
  vehicles: VehicleWithUsage[]
  reservations: Reservation[]
  trips?: VehicleTrip[]
  meId: string
  compact?: boolean
  view?: ViewFilter
  highlightId?: string | null
  onEmpty?: (vehicle: VehicleWithUsage, minutes: number) => void
  onOpen?: (reservation: Reservation) => void
  onOpenTrip?: (trip: VehicleTrip) => void
}) {
  // 보통은 px, 작게 보기는 하루 전체에 대한 비율
  const at = (minutes: number) => (compact ? `${(minutes / 1440) * 100}%` : (minutes / 60) * HOUR_PX)
  // 운행 중 박스의 끝이 '지금'을 따라가도록 주기적으로 갱신한다
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), 5_000); return () => clearInterval(timer) }, [])
  const scroller = useRef<HTMLDivElement>(null)
  const hours = useRef<HTMLDivElement>(null)
  // 작게 보기는 폭이 화면에 따라 바뀌어 최소 폭이 몇 분에 해당하는지 실제 폭으로 계산한다
  const [trackPx, setTrackPx] = useState(COMPACT_MIN_TRACK_PX)
  useEffect(() => {
    const el = hours.current
    if (!compact || !el) return
    const observer = new ResizeObserver(() => setTrackPx(el.offsetWidth || COMPACT_MIN_TRACK_PX))
    observer.observe(el)
    return () => observer.disconnect()
  }, [compact])
  const minMinutes = compact ? (MIN_BOX_COMPACT_PX / trackPx) * 1440 : (MIN_BOX_PX / HOUR_PX) * 60
  const lanes = compact ? LANE_COMPACT : LANE
  const minBox = { minWidth: compact ? MIN_BOX_COMPACT_PX : MIN_BOX_PX }
  // 업무 시간(07시)부터 보이되, 그보다 이른 예약이 있으면 그 예약이 보이게 시작 위치를 당긴다
  const earliest = Math.min(...reservations.map((r) => Math.max(0, minutesFrom(day, r.starts_at))), 7 * 60 + 60)
  useEffect(() => {
    if (scroller.current && hours.current) scroller.current.scrollLeft = (Math.max(0, Math.min(7 * 60, earliest - 60)) / 1440) * hours.current.offsetWidth
  }, [day, earliest, vehicles.length])
  const isToday = day === seoulDay()
  const nowMinutes = minutesFrom(day, new Date(now).toISOString())
  const showReserved = view === 'ALL' || view === 'RESERVED'
  const showInUse = view === 'ALL' || view === 'IN_USE'
  const showDone = view === 'ALL' || view === 'DONE'
  if (vehicles.length === 0) return <Empty>등록된 법인차량이 없습니다</Empty>
  return (
    <div ref={scroller} className={compact ? 'max-h-72 overflow-auto' : 'overflow-x-auto'}>
      <div style={compact ? { minWidth: `calc(10rem + ${COMPACT_MIN_TRACK_PX}px)` } : { width: `max(100%, calc(10rem + ${24 * HOUR_PX}px))` }}>
        <div className="sticky top-0 z-30 flex border-b border-blue-200 bg-soft text-control font-semibold text-title">
          <div className={compact ? LABEL_COMPACT : LABEL}>차량</div>
          <div ref={hours} className={`relative ${compact ? 'flex flex-1' : 'flex'}`}>
            {isToday && <span style={{ left: at(nowMinutes) }} className="absolute top-0 z-30 -translate-x-1/2 rounded-tab bg-danger px-1 text-[11px] font-semibold leading-4 text-white tabular-nums">{clock(Math.floor(nowMinutes))}</span>}
            {HOURS.map((hour) => <div key={hour} style={compact ? undefined : { width: HOUR_PX }} className={`border-l border-blue-200 px-1 py-2 tabular-nums ${compact ? 'min-w-0 flex-1' : ''}`}>{String(hour).padStart(2, '0')}</div>)}
          </div>
        </div>
        {vehicles.map((vehicle) => {
          const busy = inUseLabel(vehicle.usage)
          const own = reservations.filter((r) => r.vehicle.id === vehicle.id)
          const span = (start: number, end: number): Span => ({ start, end: Math.max(end, start + minMinutes) })
          const shownReservations = showReserved ? own.flatMap((r) => {
            const start = Math.max(0, minutesFrom(day, r.starts_at))
            const end = Math.min(1440, minutesFrom(day, r.ends_at))
            return end > start ? [{ r, start, end }] : []
          }) : []
          const shownRuns = trips.filter((t) => t.vehicle_id === vehicle.id).flatMap((t) => {
            const open = t.status === 'IN_PROGRESS'
            if (open ? !showInUse : !showDone) return []
            const start = Math.max(0, minutesFrom(day, t.started_at))
            const end = Math.min(1440, open ? nowMinutes : minutesFrom(day, t.ended_at ?? t.started_at))
            return end > start ? [{ t, open, start, end }] : []
          })
          const reservationSpans = shownReservations.map((b) => span(b.start, b.end))
          const runSpans = shownRuns.map((b) => span(b.start, b.end))
          return (
          <div key={vehicle.id} className="flex border-b border-blue-200 odd:bg-row-odd even:bg-row-even">
            {compact
              ? (
                <div className={`${LABEL_COMPACT} flex flex-col justify-center`}>
                  <p className="truncate text-[12px]"><span className="font-semibold text-title">{vehicle.model}</span> <span className="text-muted">{vehicle.plate_no}</span></p>
                </div>
              )
              : (
                <div className={LABEL}>
                  <p className="text-control font-semibold text-title">{vehicle.model}</p>
                  <p className="text-control text-muted">{vehicle.plate_no}</p>
                </div>
              )}
            <div className={`relative ${compact ? 'h-12 flex-1' : 'h-14 shrink-0'}`} style={compact ? undefined : { width: 24 * HOUR_PX }}>
              {SLOTS.map((minutes) => {
                const line = `absolute inset-y-0 ${minutes % 60 === 0 ? 'border-l border-blue-200' : 'border-l border-blue-100'}`
                const place = { left: at(minutes), width: at(SLOT_MINUTES) }
                return onEmpty && !busy
                  ? (
                    <button key={minutes} type="button" tabIndex={-1} aria-label={`${vehicleLabel(vehicle)} ${clock(minutes)} 예약`}
                      onClick={() => onEmpty(vehicle, minutes)} style={place} className={`${line} hover:bg-row-hover`} />
                  )
                  : <div key={minutes} style={place} className={line} />
              })}
              {isToday && <div aria-hidden style={{ left: at(nowMinutes) }} className="pointer-events-none absolute inset-y-0 z-20 w-px bg-danger" />}
              {shownReservations.map(({ r, start, end }) => {
                const tone = r.use_state === 'WAITING' ? 'waiting' : r.use_state === 'UNUSED' ? 'unused' : r.employee.id === meId ? 'mine' : 'reserved'
                const state = r.use_state ? STATE_LABEL[r.use_state] : null
                const full = !overlaps(span(start, end), runSpans)
                const lane = full ? lanes.full : lanes.top
                const block = {
                  title: `${state ?? '예약'} · ${r.employee.name} ${stamp(r.starts_at)}~${stamp(r.ends_at)}`,
                  style: { ...minBox, left: at(start), width: at(end - start) },
                  className: `${BOX_BASE} ${lane} ${highlightId === r.id ? 'ring-2 ring-danger ' : ''}${BOX[tone]}${onOpen ? RESERVATION_HOVER[tone] : ''}`,
                }
                // 작게 보기의 한 줄 박스는 폭이 좁아 이름만 두고 상태는 색으로 구분한다
                const sub = full ? (state ?? (compact ? null : `${timeOf(r.starts_at)}~${timeOf(r.ends_at)}`))
                  : compact ? null : (state ?? `${timeOf(r.starts_at)}~${timeOf(r.ends_at)}`)
                const content = <BoxText name={r.employee.name} sub={sub} full={full} />
                return onOpen
                  ? <button key={r.id} type="button" onClick={() => onOpen(r)} {...block}>{content}</button>
                  : <div key={r.id} {...block}>{content}</div>
              })}
              {shownRuns.map(({ t, open, start, end }) => {
                const full = !overlaps(span(start, end), reservationSpans)
                const lane = full ? lanes.full : lanes.bottom
                const block = {
                  title: `${open ? '운행 중' : '운행 완료'} · ${t.employee.name} ${stamp(t.started_at)}~${t.ended_at ? stamp(t.ended_at) : '운행 중'}`,
                  style: { ...minBox, left: at(start), width: at(end - start) },
                  className: `${BOX_BASE} ${lane} ${open ? BOX.inUse : BOX.done}${onOpenTrip ? ' hover:brightness-95' : ''}`,
                }
                const content = <BoxText name={t.employee.name} sub={compact ? null : `${timeOf(t.started_at)}~${t.ended_at ? timeOf(t.ended_at) : '운행 중'}`} full={full} />
                return onOpenTrip
                  ? <button key={t.id} type="button" onClick={() => onOpenTrip(t)} {...block}>{content}</button>
                  : <div key={t.id} {...block}>{content}</div>
              })}
            </div>
          </div>
          )
        })}
      </div>
    </div>
  )
}
