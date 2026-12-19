import { NavLink, Navigate, Outlet, useNavigate } from 'react-router-dom'
import { setSession, useSession } from '../lib/session'
import { Button } from '.'

const MENU = {
  EMPLOYEE: [['/employee/records', '개인차량 기록'], ['/employee/reservations', '차량 예약']],
  ADMIN: [['/admin/trips', '운행 기록'], ['/admin/import', '사진 일괄 등록'], ['/admin/vehicles', '차량'], ['/admin/reservations', '예약'], ['/admin/maintenance', '정비'], ['/admin/stats', '운영 현황'], ['/admin/settings', '설정·로그']],
} as const

export function Shell({ role }: { role: 'EMPLOYEE' | 'ADMIN' }) {
  const session = useSession()
  const navigate = useNavigate()
  if (session?.role !== role) return <Navigate to="/" replace />
  return (
    <div className="mx-auto min-h-screen max-w-[1800px] px-4 sm:px-6 lg:px-8">
      <header className="flex flex-wrap items-center gap-x-6 gap-y-2 py-4">
        <span className="mr-auto text-section font-semibold text-brand lg:mr-0">BizDrive</span>
        <nav aria-label="주 메뉴" className="order-last flex w-full gap-1 overflow-x-auto pb-1 lg:order-none lg:w-auto lg:flex-1">
          {MENU[role].map(([to, label]) => (
            <NavLink key={to} to={to} className={({ isActive }) => `shrink-0 whitespace-nowrap rounded-pill px-4 py-2 text-control ${isActive ? 'bg-brand font-bold text-white' : 'font-medium text-title hover:bg-blue-100'}`}>{label}</NavLink>
          ))}
        </nav>
        <span className="text-control text-muted">{session.employee.department} {session.employee.name}</span>
        <Button onClick={() => { setSession(null); navigate('/') }}>사용자 변경</Button>
      </header>
      <main className="py-4"><Outlet /></main>
    </div>
  )
}
