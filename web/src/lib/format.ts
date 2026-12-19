const TZ = 'Asia/Seoul'
const dateTime = new Intl.DateTimeFormat('ko-KR', { timeZone: TZ, month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false })
const dateOnly = new Intl.DateTimeFormat('ko-KR', { timeZone: TZ, year: 'numeric', month: '2-digit', day: '2-digit' })
const isoDay = new Intl.DateTimeFormat('en-CA', { timeZone: TZ })

export const EMPTY = '-'
export const formatDateTime = (value: string | null | undefined) => (value ? dateTime.format(new Date(value)) : EMPTY)
export const formatDate = (value: string | null | undefined) => (value ? dateOnly.format(new Date(value)) : EMPTY)
export const formatNumber = (value: number | null | undefined) => (value == null ? EMPTY : value.toLocaleString('ko-KR'))
export const formatKm = (value: number | null | undefined) => (value == null ? EMPTY : `${value.toLocaleString('ko-KR')} km`)
export const formatWon = (value: number | null | undefined) => (value == null ? EMPTY : `${value.toLocaleString('ko-KR')}원`)

/** 서울 기준 YYYY-MM-DD */
export const seoulDay = (value: Date = new Date()) => isoDay.format(value)
/** 서울 날짜와 HH:mm을 오프셋이 붙은 시각으로 바꾼다 */
export const seoulIso = (day: string, time = '00:00') => `${day}T${time}:00+09:00`
