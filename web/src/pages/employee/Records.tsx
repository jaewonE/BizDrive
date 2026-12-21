import { useMutation, useQuery } from '@tanstack/react-query'
import { Download } from 'lucide-react'
import { useState } from 'react'
import { api, downloadXlsx, unwrap, type Schemas } from '../../api/client'
import { Notice } from '../../features/reservations/Notice'
import { EMPTY, formatDateTime, formatKm, formatWon, seoulDay } from '../../lib/format'
import { Badge, Button, ErrorNote, Input, Loading, PageTitle, Panel, Table } from '../../ui'
import { REVIEW } from '../../ui/status'
import { ExpenseModal } from './ExpenseModal'

type Trip = Schemas['Trip']

const total = (trip: Trip) => {
  const e = trip.expense
  return e ? (e.fuel_cost ?? 0) + (e.toll ?? 0) + (e.parking ?? 0) + (e.per_diem ?? 0) + (e.holiday_work ?? 0) + (e.etc_amount ?? 0) : null
}

function monthRange(month: string) {
  const [year, mon] = month.split('-').map(Number)
  return { from: `${month}-01`, to: `${month}-${String(new Date(Date.UTC(year, mon, 0)).getUTCDate()).padStart(2, '0')}` }
}

export default function Records() {
  const [month, setMonth] = useState(seoulDay().slice(0, 7))
  const [selected, setSelected] = useState<Trip | null>(null)
  const [message, setMessage] = useState<{ tone: 'success' | 'warning'; text: string } | null>(null)
  const range = monthRange(month || seoulDay().slice(0, 7))

  const trips = useQuery({
    queryKey: ['trips', 'personal', range],
    refetchInterval: 1000,
    refetchIntervalInBackground: false,
    queryFn: () => unwrap(api.GET('/v1/trips', { params: { query: { vehicle_kind: 'PERSONAL', ...range, sort: 'newest', page_size: 100 } } })),
  })
  const download = useMutation({
    mutationFn: () => downloadXlsx('/v1/exports/personal-expense', { month }, `개인차량_경비정산_${month}.xlsx`),
    onMutate: () => setMessage(null),
    onSuccess: ({ blankDistanceCount }) => setMessage(
      blankDistanceCount > 0
        ? { tone: 'warning', text: `엑셀을 내려받았습니다. 거리가 비어 있는 행이 ${blankDistanceCount}건 있습니다` }
        : { tone: 'success', text: '엑셀을 내려받았습니다' },
    ),
  })

  const rows = trips.data?.items.filter((t) => t.status !== 'CANCELLED') ?? []

  return (
    <>
      <PageTitle actions={
        <Button variant="primary" disabled={!month || download.isPending} onClick={() => download.mutate()}>
          <Download size={16} />{download.isPending ? '내려받는 중' : '엑셀 내려받기'}
        </Button>
      }>개인차량 기록</PageTitle>
      <div className="flex flex-col gap-4">
        {message && <Notice tone={message.tone}>{message.text}</Notice>}
        {download.isError && <ErrorNote error={download.error} />}
        <Panel title="운행 목록" actions={<Input type="month" aria-label="월 선택" className="w-auto" value={month} onChange={(e) => setMonth(e.target.value)} />}>
          {trips.isPending ? <Loading /> : !trips.data ? <ErrorNote error={trips.error} onRetry={() => void trips.refetch()} /> : (
            <>
              <Table<Trip> rows={rows} rowKey={(t) => t.id} empty="이 달의 개인차량 운행이 없습니다" onRowClick={setSelected}
                columns={[
                  { key: 'date', header: '날짜', render: (t) => <span className="whitespace-nowrap">{formatDateTime(t.started_at)}</span> },
                  { key: 'ended', header: '도착 일시', render: (t) => <span className="whitespace-nowrap">{formatDateTime(t.ended_at)}</span> },
                  { key: 'route', header: '구간', render: (t) => `${t.origin ?? EMPTY} → ${t.destination ?? EMPTY}` },
                  { key: 'distance', header: '거리', align: 'right', render: (t) => formatKm(t.distance_km) },
                  { key: 'fuel', header: '유류비', align: 'right', render: (t) => formatWon(t.expense?.fuel_cost) },
                  { key: 'toll', header: '통행료', align: 'right', render: (t) => formatWon(t.expense?.toll) },
                  { key: 'sum', header: '합계', align: 'right', render: (t) => formatWon(total(t)) },
                  { key: 'review', header: '확인 상태', render: (t) => t.status === 'IN_PROGRESS' ? <Badge>운행 중</Badge> : <Badge tone={REVIEW[t.review_status].tone}>{REVIEW[t.review_status].label}</Badge> },
                ]} />
              {trips.data.total > trips.data.items.length && <p className="pt-3 text-control text-muted">최근 {trips.data.items.length}건만 보입니다</p>}
            </>
          )}
        </Panel>
      </div>
      {selected && <ExpenseModal key={selected.id} trip={selected} onClose={() => setSelected(null)} onSaved={() => { setSelected(null); setMessage({ tone: 'success', text: '저장했습니다' }) }} />}
    </>
  )
}
