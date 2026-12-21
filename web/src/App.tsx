import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { lazy, Suspense } from 'react'
import { HashRouter, Navigate, Route, Routes } from 'react-router-dom'
import { ApiError } from './api/client'
import { Loading } from './ui'
import { Shell } from './ui/Shell'

const Landing = lazy(() => import('./pages/Landing'))
const Records = lazy(() => import('./pages/employee/Records'))
const Reservations = lazy(() => import('./pages/employee/Reservations'))
const Trips = lazy(() => import('./pages/admin/Trips'))
const TripDetail = lazy(() => import('./pages/admin/TripDetail'))
const Vehicles = lazy(() => import('./pages/admin/Vehicles'))
const AdminReservations = lazy(() => import('./pages/admin/Reservations'))
const Maintenance = lazy(() => import('./pages/admin/Maintenance'))
const MaintenanceDetail = lazy(() => import('./pages/admin/MaintenanceDetail'))
const Stats = lazy(() => import('./pages/admin/Stats'))
const Settings = lazy(() => import('./pages/admin/Settings'))

const client = new QueryClient({
  defaultOptions: { queries: { staleTime: 5_000, retry: (count, error) => !(error instanceof ApiError) && count < 2 } },
})

export default function App() {
  return (
    <QueryClientProvider client={client}>
      <HashRouter>
        <Suspense fallback={<Loading />}>
          <Routes>
            <Route path="/" element={<Landing />} />
            <Route path="/employee" element={<Shell role="EMPLOYEE" />}>
              <Route index element={<Navigate to="reservations" replace />} />
              <Route path="records" element={<Records />} />
              <Route path="reservations" element={<Reservations />} />
            </Route>
            <Route path="/admin" element={<Shell role="ADMIN" />}>
              <Route index element={<Navigate to="stats" replace />} />
              <Route path="trips" element={<Trips />} />
              <Route path="trips/:tripId" element={<TripDetail />} />
              <Route path="import" element={<Navigate to="/admin/settings#import" replace />} />
              <Route path="vehicles" element={<Vehicles />} />
              <Route path="reservations" element={<AdminReservations />} />
              <Route path="maintenance" element={<Maintenance />} />
              <Route path="maintenance/:vehicleId" element={<MaintenanceDetail />} />
              <Route path="stats" element={<Stats />} />
              <Route path="settings" element={<Settings />} />
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </Suspense>
      </HashRouter>
    </QueryClientProvider>
  )
}
