import { seoulDay, seoulIso } from '../../lib/format'

const clock = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', hour12: false })
const monthDay = new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', month: 'numeric', day: 'numeric' })

export const HOUR_PX = 73
export const SLOT_MINUTES = 30

export const timeOf = (iso: string) => clock.format(new Date(iso)).replace('24:', '00:')
export const dayOf = (iso: string) => seoulDay(new Date(iso))
export const monthDayOf = (iso: string) => monthDay.format(new Date(iso))
/** 12/20 09:00 */
export const stamp = (iso: string) => `${monthDayOf(iso)} ${timeOf(iso)}`

export function addDays(day: string, n: number) {
  const date = new Date(`${day}T00:00:00Z`)
  date.setUTCDate(date.getUTCDate() + n)
  return date.toISOString().slice(0, 10)
}

/** 날짜 시작(서울 0시)부터 흐른 분 */
export const minutesFrom = (day: string, iso: string) => (Date.parse(iso) - Date.parse(seoulIso(day))) / 60_000

export const isoAt = (day: string, minutes: number) => {
  const extra = Math.floor(minutes / 1440)
  const rest = minutes - extra * 1440
  const hh = String(Math.floor(rest / 60)).padStart(2, '0')
  const mm = String(rest % 60).padStart(2, '0')
  return seoulIso(addDays(day, extra), `${hh}:${mm}`)
}

export const dayRange = (day: string) => ({ from: seoulIso(day), to: seoulIso(addDays(day, 1)) })
