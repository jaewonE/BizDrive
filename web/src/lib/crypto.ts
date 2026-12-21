import { sha256 } from '@noble/hashes/sha2.js'
import { bytesToHex } from '@noble/hashes/utils.js'

const CHUNK_SIZE = 256 * 1024

export async function sha256HexFallback(file: Blob): Promise<string> {
  const hasher = sha256.create()
  for (let offset = 0; offset < file.size; offset += CHUNK_SIZE) {
    const chunk = new Uint8Array(await file.slice(offset, offset + CHUNK_SIZE).arrayBuffer())
    hasher.update(chunk)
    if (offset + CHUNK_SIZE < file.size) {
      await new Promise((resolve) => setTimeout(resolve, 0))
    }
  }
  return bytesToHex(hasher.digest())
}

export async function sha256Hex(file: Blob): Promise<string> {
  if (globalThis.crypto?.subtle) {
    const digest = await globalThis.crypto.subtle.digest('SHA-256', await file.arrayBuffer())
    return bytesToHex(new Uint8Array(digest))
  }
  return sha256HexFallback(file)
}

export function randomUuid(): string {
  if (typeof globalThis.crypto?.randomUUID === 'function') {
    return globalThis.crypto.randomUUID()
  }
  const bytes = globalThis.crypto.getRandomValues(new Uint8Array(16))
  bytes[6] = (bytes[6] & 0x0f) | 0x40
  bytes[8] = (bytes[8] & 0x3f) | 0x80
  const hex = bytesToHex(bytes)
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`
}
