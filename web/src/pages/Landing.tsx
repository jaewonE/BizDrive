import { useMutation, useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, unwrap, type Schemas } from '../api/client'
import { setSession } from '../lib/session'
import { Badge, Empty, ErrorNote, Input, Loading, Tabs } from '../ui'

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

  if (health.isPending) return <Badge tone="warning">{`연결 중 ${seconds}초`}</Badge>
  if (health.isError) return <Badge tone="danger">연결 실패</Badge>
  return <Badge tone="success">연결됨</Badge>
}

export default function Landing() {
  const navigate = useNavigate()
  const [role, setRole] = useState<Role>('EMPLOYEE')
  const [search, setSearch] = useState('')
  const employees = useQuery({ queryKey: ['employees'], queryFn: () => unwrap(api.GET('/v1/employees')), staleTime: 60_000 })

  const enter = useMutation({
    mutationFn: (employeeId: string) => unwrap(api.POST('/v1/session', { body: { role, employee_id: employeeId } })),
    onSuccess: (session) => {
      setSession(session)
      navigate(session.role === 'ADMIN' ? '/admin' : '/employee')
    },
  })

  const keyword = search.trim().toLowerCase()
  const shown = employees.data?.filter((e) => `${e.name} ${e.department}`.toLowerCase().includes(keyword))

  return (
    <main className="mx-auto flex min-h-screen max-w-xl flex-col justify-center px-4 py-8 sm:px-6">
      <section className="glass flex flex-col gap-5 p-6">
        <header className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="text-display">BizDrive</h1>
          <Connection />
        </header>
        <Tabs label="역할" value={role} onChange={setRole} options={[{ value: 'EMPLOYEE', label: '일반 사원' }, { value: 'ADMIN', label: '관리자' }]} />
        <Input type="search" aria-label="이름 검색" placeholder="이름 또는 부서 검색" value={search} onChange={(e) => setSearch(e.target.value)} />
        {enter.isError && <ErrorNote error={enter.error} />}
        {employees.isPending ? <Loading />
          : employees.isError ? <ErrorNote error={employees.error} onRetry={() => void employees.refetch()} />
          : shown && shown.length === 0 ? <Empty>일치하는 이름이 없습니다</Empty>
          : (
            <ul className="flex max-h-[50vh] flex-col gap-1 overflow-y-auto">
              {shown?.map((e) => (
                <li key={e.id}>
                  <button type="button" disabled={enter.isPending} onClick={() => enter.mutate(e.id)}
                    className="flex w-full items-center justify-between gap-3 rounded-control px-4 py-3 text-left text-label hover:bg-blue-100 disabled:opacity-50">
                    <span className="font-medium text-title">{e.name}</span>
                    <span className="text-control text-muted">{enter.isPending && enter.variables === e.id ? '들어가는 중' : e.department}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
      </section>
    </main>
  )
}
