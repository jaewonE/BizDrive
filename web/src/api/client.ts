import createClient from 'openapi-fetch'
import { getSession, setSession } from '../lib/session'
import type { components, paths } from './schema'

export { sha256Hex } from '../lib/crypto'
export type Schemas = components['schemas']
const configuredApiUrl = import.meta.env.VITE_API_URL
export const API_URL =
  configuredApiUrl === ''
    ? typeof window !== 'undefined'
      ? window.location.origin
      : ''
    : (configuredApiUrl ?? 'http://localhost:8000')

export class ApiError extends Error {
  status: number
  code: string
  body: Record<string, unknown>
  constructor(status: number, body: Record<string, unknown>) {
    super(typeof body.message === 'string' ? body.message : '요청을 처리하지 못했습니다')
    this.status = status
    this.code = typeof body.code === 'string' ? body.code : 'UNKNOWN'
    this.body = body
  }
}

const WAKE_LIMIT_MS = 60_000
const NETWORK_ERROR = '서버에 연결하지 못했습니다. 잠시 뒤 다시 시도해 주세요'

/** 서버에 닿지 못하면 브라우저가 영어 TypeError를 던지므로 화면에 보일 한국어 오류로 바꾼다. */
async function send(input: RequestInfo, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(input, init)
  } catch (error) {
    if (error instanceof TypeError) throw new Error(NETWORK_ERROR, { cause: error })
    throw error
  }
}

/** 절전 중이던 DB가 깨어날 때까지(503 DB_WAKING) 같은 요청을 다시 보낸다. */
async function fetchWithWake(request: Request): Promise<Response> {
  const started = Date.now()
  for (;;) {
    const response = await send(request.clone())
    if (response.status !== 503 || Date.now() - started > WAKE_LIMIT_MS) return response
    await new Promise((resolve) => setTimeout(resolve, 3000))
  }
}

export const api = createClient<paths>({ baseUrl: API_URL, fetch: fetchWithWake })
api.use({
  onRequest({ request }) {
    const session = getSession()
    if (session) request.headers.set('Authorization', `Bearer ${session.token}`)
    return request
  },
})

type Result<T> = { data?: T; error?: unknown; response: Response }

/** 사용: const trips = await unwrap(api.GET('/v1/trips', { params: { query } })) */
export async function unwrap<T>(call: Promise<Result<T>>): Promise<T> {
  const { data, error, response } = await call
  if (!response.ok) {
    if (response.status === 401) setSession(null)
    throw new ApiError(response.status, (error ?? {}) as Record<string, unknown>)
  }
  return data as T
}

export async function downloadXlsx(path: string, query: Record<string, string>, filename: string) {
  const url = `${API_URL}${path}?${new URLSearchParams(query)}`
  const response = await fetchWithWake(
    new Request(url, { headers: { Authorization: `Bearer ${getSession()?.token ?? ''}` } }),
  )
  if (!response.ok) throw new ApiError(response.status, await response.json().catch(() => ({})))
  const link = document.createElement('a')
  link.href = URL.createObjectURL(await response.blob())
  link.download = filename
  link.click()
  URL.revokeObjectURL(link.href)
  return { blankDistanceCount: Number(response.headers.get('X-Blank-Distance-Count') ?? 0) }
}

/** 412는 원본이 이미 올라가 있다는 뜻이라 성공으로 본다. */
export async function uploadOriginal(target: Schemas['UploadTarget'] | null, file: Blob) {
  if (!target) return
  const response = await send(target.url, { method: 'PUT', headers: target.headers, body: file })
  if (!response.ok && response.status !== 412) throw new Error('사진을 올리지 못했습니다. 다시 시도해 주세요')
}
