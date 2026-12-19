import type { ReactNode } from 'react'

const TONE = { info: 'bg-info-bg text-info-fg', success: 'bg-success-bg text-success-fg', warning: 'bg-warning-bg text-warning-fg' }

export const Notice = ({ tone = 'info', children }: { tone?: keyof typeof TONE; children: ReactNode }) => (
  <p role="status" className={`rounded-control px-4 py-3 text-control ${TONE[tone]}`}>{children}</p>
)
