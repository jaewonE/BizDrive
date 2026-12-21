import { useState } from 'react'
import { NavLink, Navigate, Outlet, useNavigate } from 'react-router-dom'
import { setSession, useSession } from '../lib/session'
import { Badge, Button, Modal } from '.'

const MENU = {
  EMPLOYEE: [['/employee/reservations', '차량 예약'], ['/employee/records', '개인차량 기록']],
  ADMIN: [['/admin/stats', '운영 현황'], ['/admin/trips', '운행 기록'], ['/admin/vehicles', '차량'], ['/admin/reservations', '예약'], ['/admin/maintenance', '정비'], ['/admin/settings', '설정·로그']],
} as const

const ROLE_LABEL = { EMPLOYEE: '사원', ADMIN: '관리자' } as const

export function Shell({ role }: { role: 'EMPLOYEE' | 'ADMIN' }) {
  const session = useSession()
  const navigate = useNavigate()
  const [confirming, setConfirming] = useState(false)
  if (session?.role !== role) return <Navigate to="/" replace />
  const logout = () => { setSession(null); navigate('/') }
  return (
    <div className="mx-auto min-h-screen max-w-[1280px] px-4 sm:px-6 lg:px-8">
      <header className="flex flex-wrap items-center gap-x-6 gap-y-2 py-4">
        <span className="mr-auto text-section font-semibold text-brand lg:mr-0">BizDrive</span>
        <nav aria-label="주 메뉴" className="order-last flex w-full gap-1 overflow-x-auto pb-1 lg:order-none lg:w-auto lg:flex-1">
          {MENU[role].map(([to, label]) => (
            <NavLink key={to} to={to} className={({ isActive }) => `shrink-0 whitespace-nowrap rounded-pill px-4 py-2 text-control ${isActive ? 'bg-brand font-bold text-white' : 'font-medium text-title hover:bg-blue-100'}`}>{label}</NavLink>
          ))}
        </nav>
        <div className="flex items-center gap-3">
          <Badge tone="info">{ROLE_LABEL[role]}</Badge>
          <Button onClick={() => setConfirming(true)}>{session.employee.name}</Button>
        </div>
      </header>
      <main className="pb-4 pt-2"><Outlet /></main>
      {confirming && (
        <Modal title="로그아웃" onClose={() => setConfirming(false)} footer={<><Button onClick={() => setConfirming(false)}>취소</Button><Button variant="primary" onClick={logout}>로그아웃</Button></>}>
          <p className="text-label text-body">현재 {session.employee.department} {session.employee.name} 님({ROLE_LABEL[role]})입니다. 로그아웃할까요?</p>
        </Modal>
      )}
    </div>
  )
}
