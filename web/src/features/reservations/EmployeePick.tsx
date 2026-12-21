import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react'
import { Field } from '../../ui'
import { useEmployees } from '../trips/queries'

/** 이름이나 부서를 입력하면 바로 거르고 고르는 예약자 칸. 관리자만 쓴다. */
export function EmployeePick({ value, onChange }: { value: string; onChange: (id: string) => void }) {
  const employees = useEmployees()
  const listboxId = useId()
  const wrapperRef = useRef<HTMLDivElement>(null)
  const listRef = useRef<HTMLUListElement>(null)
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [activeIndex, setActiveIndex] = useState(0)

  const all = employees.data ?? []
  const selected = all.find((e) => e.id === value)
  const q = query.trim()
  const items = q ? all.filter((e) => `${e.name} ${e.department}`.includes(q)) : all
  const label = selected ? `${selected.name} · ${selected.department}` : ''

  const close = () => { setOpen(false); setQuery('') }
  const pick = (id: string) => { onChange(id); close() }
  const openList = () => {
    setOpen(true)
    // 처음 열 때는 지금 예약자에 맞춰 두어 위아래 키가 그 자리에서 시작한다
    setActiveIndex(Math.max(0, all.findIndex((e) => e.id === value)))
  }

  useEffect(() => {
    if (!open) return
    const onPointerDown = (e: MouseEvent) => { if (!wrapperRef.current?.contains(e.target as Node)) close() }
    document.addEventListener('mousedown', onPointerDown)
    return () => document.removeEventListener('mousedown', onPointerDown)
  }, [open])

  useEffect(() => {
    if (open) listRef.current?.querySelector<HTMLElement>(`[data-index="${activeIndex}"]`)?.scrollIntoView({ block: 'nearest' })
  }, [open, activeIndex])

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    // 한글 조합 중의 Enter는 글자 확정이라 고르기로 쓰지 않는다
    if (e.nativeEvent.isComposing) return
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      if (!open) { openList(); return }
      if (items.length === 0) return
      setActiveIndex((i) => (e.key === 'ArrowDown' ? (i + 1) % items.length : (i <= 0 ? items.length - 1 : i - 1)))
      return
    }
    if (e.key === 'Enter' && open) {
      // 열린 목록에서 Enter가 예약 저장으로 넘어가지 않게 막는다
      e.preventDefault()
      if (items[activeIndex]) pick(items[activeIndex].id)
      return
    }
    if (e.key === 'Escape' && open) {
      e.preventDefault()
      e.stopPropagation()
      e.nativeEvent.stopImmediatePropagation()
      close()
    }
  }

  const activeId = open && items[activeIndex] ? `${listboxId}-${activeIndex}` : undefined

  return (
    <Field label="예약자">{(id) => (
      <div ref={wrapperRef} className="relative">
        <input
          id={id}
          type="text"
          role="combobox"
          autoComplete="off"
          aria-expanded={open}
          aria-controls={listboxId}
          aria-autocomplete="list"
          aria-activedescendant={activeId}
          placeholder={open && label ? label : '이름 또는 부서 검색'}
          value={open ? query : label}
          onFocus={openList}
          onClick={() => { if (!open) openList() }}
          onChange={(e) => { setQuery(e.target.value); setActiveIndex(0); if (!open) setOpen(true) }}
          onKeyDown={onKeyDown}
          className="h-10 w-full rounded-control border border-[rgba(163,196,239,0.53)] bg-white/70 px-3 text-control text-body placeholder:text-muted focus:border-accent"
        />
        {open && (
          <ul ref={listRef} id={listboxId} role="listbox"
            className="absolute z-40 mt-1 max-h-60 w-full overflow-y-auto rounded-control border border-blue-300 bg-soft p-1 shadow-[0_9px_20px_rgba(33,102,203,0.12),0_2px_4px_rgba(76,138,219,0.06)]">
            {employees.isPending ? <li className="px-3 py-2 text-control text-muted">불러오는 중</li>
              : items.length === 0 ? <li className="px-3 py-2 text-control text-muted">검색 결과가 없습니다</li>
                : items.map((e, index) => (
                  <li key={e.id} id={`${listboxId}-${index}`} data-index={index} role="option" aria-selected={e.id === value}
                    onMouseEnter={() => setActiveIndex(index)}
                    onMouseDown={(event) => { event.preventDefault(); pick(e.id) }}
                    className={`cursor-pointer rounded-[9px] px-3 py-2 text-control ${index === activeIndex ? 'bg-blue-100 text-title' : e.id === value ? 'bg-row-selected text-title' : 'text-body hover:bg-blue-100'}`}>
                    <span className="font-semibold text-title">{e.name}</span> <span className="text-muted">· {e.department}</span>
                  </li>
                ))}
          </ul>
        )}
      </div>
    )}</Field>
  )
}
