import { useQuery } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, unwrap, type Schemas } from '../../api/client'
import { CHART_COLORS, currentMonthRange, formatLiters } from '../../features/admin/shared'
import { ReservationGlance } from '../../features/reservations/Glance'
import { TripBadges } from '../../features/trips/TripBadges'
import { useTrips, type Trip } from '../../features/trips/queries'
import { EMPTY, formatDateTime, formatKm, formatNumber, formatWon } from '../../lib/format'
import { Badge, Button, Empty, ErrorNote, Field, Input, Loading, Modal, PageTitle, Panel, Select, Table, type Column } from '../../ui'

type VehicleStat = Schemas['Stats']['vehicles'][number]
type UserStat = VehicleStat['users'][number]

function RecentTrips() {
  const navigate = useNavigate()
  const trips = useTrips({ sort: 'newest', page_size: 10 })
  const rows = (trips.data?.items ?? []).filter((trip) => trip.status !== 'CANCELLED').slice(0, 5)
  const columns: Column<Trip>[] = [
    { key: 'started', header: '출발 일시', render: (t) => <span className="whitespace-nowrap">{formatDateTime(t.started_at)}</span> },
    { key: 'ended', header: '도착 일시', render: (t) => <span className="whitespace-nowrap">{t.ended_at ? formatDateTime(t.ended_at) : '운행 중'}</span> },
    { key: 'vehicle', header: '차량', render: (t) => <span className="whitespace-nowrap">{t.vehicle.plate_no} <span className="text-muted">{t.vehicle.model}</span></span> },
    { key: 'employee', header: '사용자', render: (t) => <span className="whitespace-nowrap">{t.employee.name} <span className="text-muted">{t.department}</span></span> },
    { key: 'route', header: '구간', render: (t) => [t.origin, ...t.waypoints, t.destination].filter(Boolean).join(' → ') || EMPTY },
    { key: 'distance', header: '거리', align: 'right', render: (t) => formatKm(t.distance_km) },
    { key: 'status', header: '상태', render: (t) => <TripBadges trip={t} /> },
  ]

  return (
    <Panel title="최근 운행" actions={<Button onClick={() => navigate('/admin/trips')}>전체 보기</Button>}>
      {trips.isPending ? <Loading /> : !trips.data ? <ErrorNote error={trips.error} onRetry={() => trips.refetch()} /> : (
        <Table columns={columns} rows={rows} rowKey={(t) => t.id}
          onRowClick={(t) => navigate(`/admin/trips/${t.id}`, { state: { list: t.vehicle.kind === 'PERSONAL' ? 'kind=PERSONAL' : '' } })}
          empty="최근 운행 기록이 없습니다" />
      )}
    </Panel>
  )
}

export default function Stats() {
  const initialRange = useMemo(() => currentMonthRange(), [])
  const [from, setFrom] = useState(initialRange.from)
  const [to, setTo] = useState(initialRange.to)
  const [vehicleId, setVehicleId] = useState('')
  const [selectedVehicle, setSelectedVehicle] = useState<VehicleStat | null>(null)

  const vehiclesQuery = useQuery({
    queryKey: ['vehicles', { kind: 'CORPORATE', includeArchived: true }],
    queryFn: () =>
      unwrap(
        api.GET('/v1/vehicles', {
          params: { query: { kind: 'CORPORATE', include_archived: true } },
        }),
      ),
  })

  const statsQuery = useQuery({
    queryKey: ['admin-stats', { from, to, vehicleId }],
    refetchInterval: 1000,
    refetchIntervalInBackground: false,
    enabled: Boolean(from && to && from <= to),
    queryFn: () =>
      unwrap(
        api.GET('/v1/admin/stats', {
          params: {
            query: {
              from,
              to,
              ...(vehicleId ? { vehicle_id: vehicleId } : {}),
            },
          },
        }),
      ),
  })

  const totals = useMemo(() => {
    const vehicles = statsQuery.data?.vehicles ?? []
    return vehicles.reduce(
      (acc, v) => ({
        distanceKm: acc.distanceKm + v.distance_km,
        tripCount: acc.tripCount + v.trip_count,
        refuelLiters: acc.refuelLiters + v.refuel_liters,
        refuelAmount: acc.refuelAmount + v.refuel_amount,
      }),
      { distanceKm: 0, tripCount: 0, refuelLiters: 0, refuelAmount: 0 },
    )
  }, [statsQuery.data])

  const chartData = useMemo(() => {
    return (statsQuery.data?.vehicles ?? []).map((v) => ({
      name: v.vehicle.plate_no,
      model: v.vehicle.model,
      distance_km: v.distance_km,
      trip_count: v.trip_count,
    }))
  }, [statsQuery.data])

  const columns: Column<VehicleStat>[] = [
    {
      key: 'vehicle',
      header: '차량',
      render: (row) => (
        <span className="whitespace-nowrap"><span className="font-semibold text-title">{row.vehicle.plate_no}</span> <span className="text-muted">{row.vehicle.model}</span></span>
      ),
    },
    { key: 'distance_km', header: '거리', align: 'right', render: (row) => formatKm(row.distance_km) },
    { key: 'trip_count', header: '이용 횟수', align: 'right', render: (row) => `${formatNumber(row.trip_count)}회` },
    { key: 'refuel_liters', header: '주유량', align: 'right', render: (row) => formatLiters(row.refuel_liters) },
    { key: 'refuel_amount', header: '주유 금액', align: 'right', render: (row) => formatWon(row.refuel_amount) },
    { key: 'corporate_card_amount', header: '법인카드', align: 'right', render: (row) => formatWon(row.corporate_card_amount) },
    { key: 'personal_card_amount', header: '개인카드', align: 'right', render: (row) => formatWon(row.personal_card_amount) },
  ]

  const userColumns: Column<UserStat>[] = [
    {
      key: 'employee',
      header: '이용자',
      render: (row) => (
        <div className="flex flex-col">
          <span className="font-semibold text-title">{row.employee.name}</span>
          <span className="text-control text-muted">{row.employee.department}</span>
        </div>
      ),
    },
    { key: 'trip_count', header: '이용 횟수', align: 'right', render: (row) => `${formatNumber(row.trip_count)}회` },
    { key: 'distance_km', header: '거리', align: 'right', render: (row) => formatKm(row.distance_km) },
    {
      key: 'period',
      header: '이용 기간',
      render: (row) => `${formatDateTime(row.first_started_at)} ~ ${formatDateTime(row.last_ended_at)}`,
    },
  ]

  const invalidRange = Boolean(from && to && from > to)

  return (
    <>
      <PageTitle
        actions={
          statsQuery.data && (
            <Link to={`/admin/trips?${new URLSearchParams({ review: 'UNCONFIRMED', from, to, ...(vehicleId ? { vehicle: vehicleId } : {}) })}`} className="rounded-pill hover:opacity-85">
              <Badge tone={statsQuery.data.excluded_unconfirmed > 0 ? 'warning' : 'neutral'}>
                미확인 {formatNumber(statsQuery.data.excluded_unconfirmed)}건 제외 · 운행 기록 보기
              </Badge>
            </Link>
          )
        }
      >
        운영 현황
      </PageTitle>
      <div className="flex flex-col gap-6">
        <RecentTrips />
        <ReservationGlance />

        <Panel>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <Field label="시작일" error={invalidRange ? '종료일보다 빠르거나 같아야 합니다' : undefined}>
              {(id) => <Input id={id} type="date" value={from} onChange={(e) => setFrom(e.target.value)} />}
            </Field>
            <Field label="종료일">
              {(id) => <Input id={id} type="date" value={to} onChange={(e) => setTo(e.target.value)} />}
            </Field>
            <Field label="차량">
              {(id) => (
                <Select id={id} value={vehicleId} onChange={(e) => setVehicleId(e.target.value)}>
                  <option value="">전체 법인차량</option>
                  {(vehiclesQuery.data ?? []).map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.plate_no} ({v.model})
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          </div>
        </Panel>

        {statsQuery.isLoading && <Loading />}
        {statsQuery.isError && !statsQuery.data && <ErrorNote error={statsQuery.error} onRetry={() => statsQuery.refetch()} />}

        {statsQuery.data && (
          <>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div className="glass p-6">
                <p className="text-label font-medium text-muted">총 거리</p>
                <p className="mt-2 text-metric font-semibold tabular-nums text-title">{formatKm(totals.distanceKm)}</p>
              </div>
              <div className="glass p-6">
                <p className="text-label font-medium text-muted">이용 횟수</p>
                <p className="mt-2 text-metric font-semibold tabular-nums text-title">{formatNumber(totals.tripCount)}회</p>
              </div>
              <div className="glass p-6">
                <p className="text-label font-medium text-muted">주유량</p>
                <p className="mt-2 text-metric font-semibold tabular-nums text-title">{formatLiters(totals.refuelLiters)}</p>
              </div>
              <div className="glass p-6">
                <p className="text-label font-medium text-muted">주유 금액</p>
                <p className="mt-2 text-metric font-semibold tabular-nums text-title">{formatWon(totals.refuelAmount)}</p>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
              <Panel title="차량별 이동거리 (km)">
                {chartData.length === 0 ? (
                  <Empty>집계할 운행 기록이 없습니다</Empty>
                ) : (
                  <div className="h-64 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={chartData} margin={{ top: 8, right: 16, left: 0, bottom: 8 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#BFD3F6" vertical={false} />
                        <XAxis dataKey="name" tick={{ fill: '#334155', fontSize: 13 }} axisLine={{ stroke: '#BFD3F6' }} tickLine={false} />
                        <YAxis tick={{ fill: '#526174', fontSize: 12 }} axisLine={false} tickLine={false} />
                        <Tooltip
                          formatter={(value) => [formatKm(Number(value ?? 0)), '거리']}
                          contentStyle={{ backgroundColor: '#F5F8FE', borderColor: '#BFD3F6', borderRadius: 12 }}
                        />
                        <Bar dataKey="distance_km" fill={CHART_COLORS[0]} maxBarSize={48} radius={[6, 6, 0, 0]} isAnimationActive={false} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </Panel>

              <Panel title="차량별 이용 횟수">
                {chartData.length === 0 ? (
                  <Empty>집계할 운행 기록이 없습니다</Empty>
                ) : (
                  <div className="h-64 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={chartData} margin={{ top: 8, right: 16, left: 0, bottom: 8 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#BFD3F6" vertical={false} />
                        <XAxis dataKey="name" tick={{ fill: '#334155', fontSize: 13 }} axisLine={{ stroke: '#BFD3F6' }} tickLine={false} />
                        <YAxis allowDecimals={false} tick={{ fill: '#526174', fontSize: 12 }} axisLine={false} tickLine={false} />
                        <Tooltip
                          formatter={(value) => [`${formatNumber(Number(value ?? 0))}회`, '이용 횟수']}
                          contentStyle={{ backgroundColor: '#F5F8FE', borderColor: '#BFD3F6', borderRadius: 12 }}
                        />
                        <Bar dataKey="trip_count" fill={CHART_COLORS[1]} maxBarSize={48} radius={[6, 6, 0, 0]} isAnimationActive={false} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </Panel>
            </div>

            <Panel title="차량별 상세">
              <Table
                columns={columns}
                rows={statsQuery.data.vehicles}
                rowKey={(row) => row.vehicle.id}
                onRowClick={(row) => setSelectedVehicle(row)}
                selectedKey={selectedVehicle?.vehicle.id}
                empty="해당 기간의 확인된 법인차량 운행 기록이 없습니다"
              />
            </Panel>
          </>
        )}

        {selectedVehicle && (
          <Modal
            wide
            title={`${selectedVehicle.vehicle.plate_no} (${selectedVehicle.vehicle.model}) 이용자 내역`}
            onClose={() => setSelectedVehicle(null)}
            footer={<Button onClick={() => setSelectedVehicle(null)}>닫기</Button>}
          >
            <Table
              columns={userColumns}
              rows={selectedVehicle.users}
              rowKey={(row) => row.employee.id}
              empty="이용자 내역이 없습니다"
            />
          </Modal>
        )}
      </div>
    </>
  )
}
