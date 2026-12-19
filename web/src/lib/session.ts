import { useSyncExternalStore } from 'react'
import type { components } from '../api/schema'

export type Session = components['schemas']['Session']
const KEY = 'bizdrive.session'
const listeners = new Set<() => void>()
let current = read()

function read(): Session | null {
  try {
    const value = JSON.parse(localStorage.getItem(KEY) ?? 'null') as Session | null
    return value && new Date(value.expires_at) > new Date() ? value : null
  } catch {
    return null
  }
}

export const getSession = () => current

export function setSession(value: Session | null) {
  current = value
  if (value) localStorage.setItem(KEY, JSON.stringify(value))
  else localStorage.removeItem(KEY)
  listeners.forEach((notify) => notify())
}

export const useSession = () =>
  useSyncExternalStore((notify) => {
    listeners.add(notify)
    return () => listeners.delete(notify)
  }, getSession)
