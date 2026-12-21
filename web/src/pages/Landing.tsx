import { useMutation, useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, unwrap, type Schemas } from '../api/client'
import { setSession } from '../lib/session'
import { Button, Empty, ErrorNote, Field, Loading, Select } from '../ui'

type Role = Schemas['Role']

/** DB가 절전에서 깨어나는 동안(최대 60초) 연결 중으로 보여 준다. 재시도는 api 클라이언트가 한다. */
function Connection() {
  const health = useQuery({ queryKey: ['health'], queryFn: () => unwrap(api.GET('/v1/health')), retry: false, staleTime: 30_000 })
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    if (!health.isPending) return
    const timer = setInterval(() => setSeconds((s) => s + 1), 1000)
    return () => clearInterval(timer)
  }, [health.isPending])

  const label = health.isPending ? `연결 중 ${seconds}초` : health.isError ? '연결 실패' : '연결됨'
  return <p role="status" className="fixed bottom-3 right-4 text-control text-muted">{label}</p>
}

function RolePanel({ title, enterLabel, role, employees, pending, onEnter }: {
  title: string
  enterLabel: string
  role: Role
  employees: Schemas['Employee'][]
  pending: boolean
  onEnter: (role: Role, employeeId: string) => void
}) {
  const [employeeId, setEmployeeId] = useState('')
  const selected = employeeId || employees[0]?.id
  return (
    <section className="glass flex flex-col gap-5 p-6">
      <h2 className="text-section">{title}</h2>
      <Field label="이름">
        {(id) => (
          <Select id={id} value={selected} onChange={(e) => setEmployeeId(e.target.value)}>
            {employees.map((e) => <option key={e.id} value={e.id}>{e.name} · {e.department}</option>)}
          </Select>
        )}
      </Field>
      <Button variant="primary" className="mt-auto" disabled={pending || !selected} onClick={() => selected && onEnter(role, selected)}>
        {enterLabel}
      </Button>
    </section>
  )
}

export default function Landing() {
  const navigate = useNavigate()
  const employees = useQuery({ queryKey: ['employees'], queryFn: () => unwrap(api.GET('/v1/employees')), staleTime: 60_000 })

  const enter = useMutation({
    mutationFn: ({ role, employeeId }: { role: Role; employeeId: string }) => unwrap(api.POST('/v1/session', { body: { role, employee_id: employeeId } })),
    onSuccess: (session) => {
      setSession(session)
      navigate(session.role === 'ADMIN' ? '/admin' : '/employee')
    },
  })

  return (
    <main className="mx-auto flex min-h-screen max-w-[880px] flex-col justify-center gap-8 px-4 py-12 sm:px-6">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-display text-brand">BizDrive</h1>
          <p className="mt-1 text-control text-muted">계기판 사진으로 차량 운행·예약·정산을 한 번에</p>
        </div>
      </header>
      <Connection />
      {enter.isError && <ErrorNote error={enter.error} />}
      {employees.isPending ? <Loading />
        : employees.isError ? <ErrorNote error={employees.error} onRetry={() => void employees.refetch()} />
        : employees.data.length === 0 ? <Empty>등록된 사원이 없습니다</Empty>
        : (
          <div className="grid gap-6 sm:grid-cols-2">
            <RolePanel title="일반 사원" enterLabel="사원으로 입장" role="EMPLOYEE" employees={employees.data} pending={enter.isPending} onEnter={(role, employeeId) => enter.mutate({ role, employeeId })} />
            <RolePanel title="관리자" enterLabel="관리자로 입장" role="ADMIN" employees={employees.data} pending={enter.isPending} onEnter={(role, employeeId) => enter.mutate({ role, employeeId })} />
          </div>
        )}
    </main>
  )
}
