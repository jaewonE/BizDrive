import { X } from 'lucide-react'
import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react'
import { Badge } from '../../ui'
import { searchProjects, type Project } from './queries'

const DEBOUNCE_MS = 300
const projectLabel = (p: Project) => `${p.code} ${p.name}`

export function ProjectPicker({
  id,
  value,
  disabled,
  placeholder = '프로젝트 번호나 이름 검색',
  onChange,
}: {
  id?: string
  value: Project | null
  disabled?: boolean
  placeholder?: string
  onChange: (project: Project | null) => void
}) {
  const listboxId = useId()
  const wrapperRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const seqRef = useRef(0)
  const abortRef = useRef<AbortController | null>(null)
  const timerRef = useRef<number | null>(null)

  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [items, setItems] = useState<Project[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [activeIndex, setActiveIndex] = useState(-1)

  const cancelPending = () => {
    if (timerRef.current != null) {
      window.clearTimeout(timerRef.current)
      timerRef.current = null
    }
    abortRef.current?.abort()
    abortRef.current = null
  }

  const runSearch = async (raw: string) => {
    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller
    const seq = ++seqRef.current
    const q = raw.trim()
    setLoading(true)
    setError(null)
    try {
      const result = await searchProjects(q.length >= 2 ? q : undefined, controller.signal)
      if (seq !== seqRef.current) return
      setItems(result)
      setActiveIndex(result.length > 0 ? 0 : -1)
    } catch (e) {
      if (controller.signal.aborted || seq !== seqRef.current) return
      setItems([])
      setActiveIndex(-1)
      setError(e instanceof Error ? e.message : '프로젝트를 불러오지 못했습니다')
    } finally {
      if (seq === seqRef.current) setLoading(false)
    }
  }

  useEffect(() => {
    if (!open || disabled) {
      cancelPending()
      return
    }
    const q = query.trim()
    const delay = q.length < 2 ? 0 : DEBOUNCE_MS
    if (timerRef.current != null) window.clearTimeout(timerRef.current)
    timerRef.current = window.setTimeout(() => {
      void runSearch(q.length < 2 ? '' : q)
    }, delay)
    return () => cancelPending()
  }, [open, query, disabled])

  useEffect(() => () => cancelPending(), [])

  useEffect(() => {
    if (!open) return
    const onPointerDown = (e: MouseEvent) => {
      if (!wrapperRef.current?.contains(e.target as Node)) {
        setOpen(false)
        setQuery('')
      }
    }
    document.addEventListener('mousedown', onPointerDown)
    return () => document.removeEventListener('mousedown', onPointerDown)
  }, [open])

  const selectProject = (project: Project) => {
    onChange(project)
    setOpen(false)
    setQuery('')
    setActiveIndex(-1)
  }

  const clearSelection = () => {
    onChange(null)
    setQuery('')
    setActiveIndex(-1)
    inputRef.current?.focus()
  }

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (disabled) return
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      if (!open) {
        setOpen(true)
        return
      }
      if (items.length > 0) setActiveIndex((i) => (i + 1) % items.length)
      return
    }
    if (e.key === 'ArrowUp') {
      e.preventDefault()
      if (!open) {
        setOpen(true)
        return
      }
      if (items.length > 0) setActiveIndex((i) => (i <= 0 ? items.length - 1 : i - 1))
      return
    }
    if (e.key === 'Enter' && open) {
      if (activeIndex >= 0 && items[activeIndex]) {
        e.preventDefault()
        selectProject(items[activeIndex])
      }
      return
    }
    if (e.key === 'Escape' && open) {
      e.preventDefault()
      e.stopPropagation()
      e.nativeEvent.stopImmediatePropagation()
      setOpen(false)
      setQuery('')
      setActiveIndex(-1)
    }
  }

  const displayValue = open ? query : value ? projectLabel(value) : ''
  const activeOptionId = open && activeIndex >= 0 && items[activeIndex] ? `${listboxId}-${activeIndex}` : undefined

  return (
    <div ref={wrapperRef} className="relative">
      <div className="relative flex items-center">
        <input
          ref={inputRef}
          id={id}
          type="text"
          role="combobox"
          autoComplete="off"
          disabled={disabled}
          aria-expanded={open}
          aria-controls={listboxId}
          aria-autocomplete="list"
          aria-activedescendant={activeOptionId}
          placeholder={value && open ? projectLabel(value) : placeholder}
          value={displayValue}
          onFocus={() => {
            if (!disabled) setOpen(true)
          }}
          onChange={(e) => {
            setQuery(e.target.value)
            if (!open) setOpen(true)
          }}
          onKeyDown={onKeyDown}
          className="h-10 w-full rounded-control border border-[rgba(163,196,239,0.53)] bg-white/70 pl-3 pr-9 text-control text-body placeholder:text-muted focus:border-accent disabled:bg-blue-100 disabled:text-muted"
        />
        {value && !disabled && (
          <button
            type="button"
            aria-label="프로젝트 선택 해제"
            title="선택 해제"
            onClick={clearSelection}
            className="absolute right-1.5 inline-flex size-7 items-center justify-center rounded-control text-muted hover:bg-blue-100 hover:text-title"
          >
            <X size={16} aria-hidden />
          </button>
        )}
      </div>

      {value && value.completed && !open && (
        <div className="mt-1">
          <Badge tone="neutral">완료</Badge>
        </div>
      )}

      {open && !disabled && (
        <ul
          id={listboxId}
          role="listbox"
          className="absolute z-40 mt-1 max-h-60 w-full overflow-y-auto rounded-control border border-blue-300 bg-soft p-1 shadow-[0_9px_20px_rgba(33,102,203,0.12),0_2px_4px_rgba(76,138,219,0.06)]"
        >
          {query.trim().length < 2 && (
            <li aria-hidden className="px-3 py-1.5 text-control font-medium text-muted">
              최근 사용한 프로젝트
            </li>
          )}
          {loading ? (
            <li className="px-3 py-2 text-control text-muted">검색 중</li>
          ) : error ? (
            <li role="alert" className="px-3 py-2 text-control text-danger-fg">{error}</li>
          ) : items.length === 0 ? (
            <li className="px-3 py-2 text-control text-muted">검색 결과가 없습니다</li>
          ) : (
            items.map((project, index) => {
              const selected = value?.id === project.id
              const active = index === activeIndex
              return (
                <li
                  key={project.id}
                  id={`${listboxId}-${index}`}
                  role="option"
                  aria-selected={selected}
                  onMouseEnter={() => setActiveIndex(index)}
                  onMouseDown={(e) => {
                    e.preventDefault()
                    selectProject(project)
                  }}
                  className={`flex cursor-pointer items-center justify-between gap-2 rounded-[9px] px-3 py-2 text-control ${
                    active ? 'bg-blue-100 text-title' : selected ? 'bg-row-selected text-title' : 'text-body hover:bg-blue-100'
                  }`}
                >
                  <span className="min-w-0 truncate">
                    <span className="font-semibold tabular-nums text-title">{project.code}</span>{' '}
                    <span>{project.name}</span>
                  </span>
                  {project.completed && <Badge tone="neutral">완료</Badge>}
                </li>
              )
            })
          )}
        </ul>
      )}
    </div>
  )
}
