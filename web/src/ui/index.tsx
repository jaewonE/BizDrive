import { X } from 'lucide-react'
import { useEffect, useId, useState, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes } from 'react'

const cx = (...parts: (string | false | undefined)[]) => parts.filter(Boolean).join(' ')

const BUTTON = {
  primary: 'bg-brand text-white hover:bg-brand-hover',
  secondary: 'bg-blue-100 text-title hover:bg-blue-200',
  danger: 'bg-danger text-white hover:bg-danger-hover',
}
export function Button({ variant = 'secondary', large, className, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: keyof typeof BUTTON; large?: boolean }) {
  return (
    <button type="button" {...rest}
      className={cx('inline-flex shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-control font-[650] disabled:opacity-50', large ? 'h-12 px-8 text-label' : 'h-[38px] px-[14px] text-control', BUTTON[variant], className)} />
  )
}

export function IconButton({ label, children, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button type="button" aria-label={label} title={label} {...rest}
      className="inline-flex size-10 items-center justify-center rounded-control text-muted hover:bg-blue-100">{children}</button>
  )
}

const CONTROL = 'w-full rounded-control border border-[rgba(163,196,239,0.53)] bg-white/70 px-3 text-control text-body placeholder:text-muted focus:border-accent disabled:bg-blue-100 disabled:text-muted aria-invalid:border-danger'

/** 라벨은 입력칸 위. children은 id를 받는 함수다: <Field label="목적지">{(id) => <Input id={id} />}</Field> */
export function Field({ label, error, className, children }: { label: string; error?: string; className?: string; children: (id: string) => ReactNode }) {
  const id = useId()
  return (
    <div className={cx('flex flex-col gap-1', className)}>
      <label htmlFor={id} className="text-label font-medium text-title">{label}</label>
      {children(id)}
      {error && <p role="alert" className="text-control text-danger-fg">{error}</p>}
    </div>
  )
}
export const Input = ({ className, ...rest }: InputHTMLAttributes<HTMLInputElement>) => <input {...rest} className={cx(CONTROL, 'h-10', className)} />
export const Select = ({ className, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) => <select {...rest} className={cx(CONTROL, 'h-10', className)} />

/** 유리 패널. 패널 안에 패널을 다시 넣지 않는다. */
export function Panel({ title, actions, className, children }: { title?: ReactNode; actions?: ReactNode; className?: string; children: ReactNode }) {
  return (
    <section className={cx('glass p-6', className)}>
      {(title || actions) && (
        <header className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-section">{title}</h2>
          <div className="flex flex-wrap gap-3">{actions}</div>
        </header>
      )}
      {children}
    </section>
  )
}

export function PageTitle({ children, actions }: { children: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-[18px] flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-display">{children}</h1>
      <div className="flex flex-wrap gap-3">{actions}</div>
    </div>
  )
}

const BADGE = {
  success: 'bg-success-bg text-success-fg',
  info: 'bg-info-bg text-info-fg',
  warning: 'bg-warning-bg text-warning-fg',
  danger: 'bg-danger-bg text-danger-fg',
  neutral: 'border border-blue-200 bg-soft text-muted',
}
export type Tone = keyof typeof BADGE
export const Badge = ({ tone = 'neutral', children }: { tone?: Tone; children: ReactNode }) => (
  <span className={cx('inline-flex items-center whitespace-nowrap rounded-pill px-3 py-1 text-control font-[650]', BADGE[tone])}>{children}</span>
)

export function Tabs<T extends string>({ value, options, onChange, label }: { value: T; options: { value: T; label: string }[]; onChange: (value: T) => void; label: string }) {
  return (
    <div role="tablist" aria-label={label} className="inline-flex gap-1 rounded-control bg-blue-100 p-1">
      {options.map((option) => (
        <button key={option.value} type="button" role="tab" aria-selected={option.value === value} onClick={() => onChange(option.value)}
          className={cx('rounded-tab px-3 py-[7px] text-tab font-[650]', option.value === value ? 'bg-brand text-white' : 'text-title hover:bg-blue-200')}>{option.label}</button>
      ))}
    </div>
  )
}

export type Column<T> = { key: string; header: string; align?: 'right'; render: (row: T) => ReactNode }
export function Table<T>({ columns, rows, rowKey, onRowClick, rowClickable, selectedKey, empty }: {
  columns: Column<T>[]; rows: T[]; rowKey: (row: T) => string; onRowClick?: (row: T) => void; rowClickable?: (row: T) => boolean; selectedKey?: string; empty: string
}) {
  if (rows.length === 0) return <Empty>{empty}</Empty>
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-label tabular-nums">
        <thead className="sticky top-0">
          <tr className="border-b border-blue-200 bg-row-head">
            {columns.map((c) => <th key={c.key} scope="col" className={cx('whitespace-nowrap px-4 py-3 font-semibold text-title', c.align === 'right' ? 'text-right' : 'text-left')}>{c.header}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const key = rowKey(row)
            const click = onRowClick && (rowClickable?.(row) ?? true) ? onRowClick : undefined
            return (
              <tr key={key} onClick={click && (() => click(row))} tabIndex={click ? 0 : undefined}
                onKeyDown={click && ((e) => { if (e.key === 'Enter' && e.target === e.currentTarget) click(row) })}
                className={cx('border-b border-blue-200', key === selectedKey ? 'bg-row-selected' : 'odd:bg-row-odd even:bg-row-even hover:bg-row-hover', click && 'cursor-pointer')}>
                {columns.map((c) => <td key={c.key} className={cx('px-4 py-3', c.align === 'right' && 'whitespace-nowrap text-right')}>{c.render(row)}</td>)}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

export function Modal({ title, onClose, footer, wide, children }: { title: string; onClose: () => void; footer?: ReactNode; wide?: boolean; children: ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-[rgba(11,31,77,0.28)] p-4" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <div role="dialog" aria-modal="true" aria-label={title}
        className={cx('max-h-[90vh] w-full overflow-y-auto rounded-control bg-soft p-6 shadow-[0_24px_64px_rgba(0,59,144,0.30),0_4px_16px_rgba(0,59,144,0.08)] sm:p-8', wide ? 'max-w-4xl' : 'max-w-lg')}>
        <header className="mb-4 flex items-center justify-between gap-3">
          <h2 className="text-section">{title}</h2>
          <IconButton label="닫기" onClick={onClose}><X size={20} /></IconButton>
        </header>
        {children}
        {footer && <footer className="mt-6 flex justify-end gap-3">{footer}</footer>}
      </div>
    </div>
  )
}

/** 누르면 크게 본다 */
export function Photo({ url, alt, className }: { url: string | null; alt: string; className?: string }) {
  const [open, setOpen] = useState(false)
  const frame = cx('overflow-hidden rounded-control border border-blue-200 bg-soft', className ?? 'aspect-[4/3] w-full')
  if (!url) return <div className={cx(frame, 'flex items-center justify-center text-control text-muted')}>사진 없음</div>
  return (
    <>
      <button type="button" className={cx(frame, 'block')} onClick={(e) => { e.stopPropagation(); setOpen(true) }} aria-label={`${alt} 크게 보기`}>
        <img src={url} alt={alt} className="size-full object-contain" />
      </button>
      {open && <Modal wide title={alt} onClose={() => setOpen(false)}><img src={url} alt={alt} className="max-h-[75vh] w-full object-contain" /></Modal>}
    </>
  )
}

export const Empty = ({ children }: { children: ReactNode }) => <p className="py-8 text-center text-muted">{children}</p>
export const Loading = () => <p role="status" className="py-8 text-center text-muted">불러오는 중</p>
export const ErrorNote = ({ error, onRetry }: { error: unknown; onRetry?: () => void }) => (
  <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-control bg-danger-bg px-4 py-3 text-control text-danger-fg">
    <span>{error instanceof Error ? error.message : '요청을 처리하지 못했습니다'}</span>
    {onRetry && <Button onClick={onRetry}>다시 시도</Button>}
  </div>
)
