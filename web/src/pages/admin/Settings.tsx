import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState, type FormEvent } from 'react'
import { api, ApiError, unwrap, type Schemas } from '../../api/client'
import { ACTOR_LABEL, currentMonthRange, formatMs, formatUsd, summarizeDiff } from '../../features/admin/shared'
import { EMPTY, formatDateTime, formatNumber } from '../../lib/format'
import { Badge, Button, ErrorNote, Field, Input, Loading, PageTitle, Panel, Select, Table, type Column } from '../../ui'

type SettingsData = Schemas['Settings']
type AuditLog = Schemas['AuditLog']

const LOG_PAGE_SIZE = 50

type MetricsRow = {
  engine: string
  model: string
  accepted: number
  escalated: number
  rejected: number
  error: number
  p50_ms: number
  max_ms: number
  cost_usd: number
}

export default function Settings() {
  const initialRange = useMemo(() => currentMonthRange(), [])
  const [metricsFrom, setMetricsFrom] = useState(initialRange.from)
  const [metricsTo, setMetricsTo] = useState(initialRange.to)
  const [entityFilter, setEntityFilter] = useState('')

  return (
    <div className="flex flex-col gap-6">
      <PageTitle>설정·로그</PageTitle>
      <SettingsFormPanel />
      <AnalysisMetricsPanel from={metricsFrom} to={metricsTo} onFromChange={setMetricsFrom} onToChange={setMetricsTo} />
      <AuditLogsPanel entityFilter={entityFilter} onEntityFilterChange={setEntityFilter} />
    </div>
  )
}

function SettingsFormPanel() {
  const queryClient = useQueryClient()
  const [draft, setDraft] = useState<{
    maxDistance: string
    fuelUnitPrice: string
    dueSoonRatio: string
    dailyVlmLimit: string
  } | null>(null)
  const [validationError, setValidationError] = useState<string | null>(null)
  const [savedMessage, setSavedMessage] = useState<string | null>(null)

  const settingsQuery = useQuery({
    queryKey: ['admin-settings'],
    queryFn: () => unwrap(api.GET('/v1/admin/settings')),
  })

  const values = draft ?? {
    maxDistance: settingsQuery.data ? String(settingsQuery.data.max_distance_km_per_day) : '',
    fuelUnitPrice: settingsQuery.data ? String(settingsQuery.data.fuel_unit_price) : '',
    dueSoonRatio: settingsQuery.data ? String(settingsQuery.data.maintenance_due_soon_ratio) : '',
    dailyVlmLimit: settingsQuery.data ? String(settingsQuery.data.daily_vlm_call_limit) : '',
  }

  const updateField = (key: keyof typeof values, value: string) => {
    setDraft({ ...values, [key]: value })
  }

  const saveMutation = useMutation({
    mutationFn: (body: SettingsData) => unwrap(api.PUT('/v1/admin/settings', { body })),
    onSuccess: (data) => {
      setDraft(null)
      queryClient.setQueryData(['admin-settings'], data)
      queryClient.invalidateQueries({ queryKey: ['admin-settings'] })
      queryClient.invalidateQueries({ queryKey: ['maintenance'] })
      queryClient.invalidateQueries({ queryKey: ['admin-logs'] })
      setSavedMessage('설정을 저장했습니다')
    },
    onError: (err) => {
      if (err instanceof ApiError && err.code === 'VERSION_CONFLICT') {
        setDraft(null)
        queryClient.invalidateQueries({ queryKey: ['admin-settings'] })
      }
    },
  })

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault()
    setSavedMessage(null)

    const maxDist = Number(values.maxDistance)
    const unitPrice = Number(values.fuelUnitPrice)
    const ratio = Number(values.dueSoonRatio)
    const vlmLimit = Number(values.dailyVlmLimit)

    if (!Number.isInteger(maxDist) || maxDist < 1) {
      setValidationError('거리 상한은 1 이상의 정수여야 합니다')
      return
    }
    if (!Number.isInteger(unitPrice) || unitPrice < 1) {
      setValidationError('유류비 단가는 1 이상의 정수여야 합니다')
      return
    }
    if (!Number.isFinite(ratio) || ratio <= 0 || ratio > 1) {
      setValidationError('정비 알림 비율은 0 초과 1 이하의 숫자여야 합니다')
      return
    }
    if (!Number.isInteger(vlmLimit) || vlmLimit < 0) {
      setValidationError('terra 하루 한도는 0 이상의 정수여야 합니다')
      return
    }

    setValidationError(null)
    saveMutation.mutate({
      max_distance_km_per_day: maxDist,
      fuel_unit_price: unitPrice,
      maintenance_due_soon_ratio: ratio,
      daily_vlm_call_limit: vlmLimit,
    })
  }

  return (
    <Panel
      title="운영 설정"
      actions={
        <Button type="submit" form="settings-form" variant="primary" disabled={settingsQuery.isLoading || saveMutation.isPending}>
          {saveMutation.isPending ? '저장 중...' : '저장'}
        </Button>
      }
    >
      {settingsQuery.isLoading && <Loading />}
      {settingsQuery.isError && <ErrorNote error={settingsQuery.error} onRetry={() => settingsQuery.refetch()} />}

      {settingsQuery.data && (
        <form id="settings-form" onSubmit={handleSubmit} className="flex flex-col gap-4">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Field label="하루 거리 상한 (km)">
              {(id) => (
                <Input
                  id={id}
                  type="number"
                  min={1}
                  step={1}
                  inputMode="numeric"
                  value={values.maxDistance}
                  onChange={(e) => updateField('maxDistance', e.target.value)}
                />
              )}
            </Field>
            <Field label="유류비 단가 (원/L)">
              {(id) => (
                <>
                  <Input
                    id={id}
                    type="number"
                    min={1}
                    step={1}
                    inputMode="numeric"
                    value={values.fuelUnitPrice}
                    onChange={(e) => updateField('fuelUnitPrice', e.target.value)}
                  />
                  <span className="text-control text-muted">엑셀 양식 표시용 · 정산 계산에 쓰지 않음</span>
                </>
              )}
            </Field>
            <Field label="정비 알림 비율 (0~1)">
              {(id) => (
                <Input
                  id={id}
                  type="number"
                  min={0.01}
                  max={1}
                  step={0.01}
                  inputMode="decimal"
                  value={values.dueSoonRatio}
                  placeholder="0.9"
                  onChange={(e) => updateField('dueSoonRatio', e.target.value)}
                />
              )}
            </Field>
            <Field label="terra 하루 한도 (회)">
              {(id) => (
                <Input
                  id={id}
                  type="number"
                  min={0}
                  step={1}
                  inputMode="numeric"
                  value={values.dailyVlmLimit}
                  onChange={(e) => updateField('dailyVlmLimit', e.target.value)}
                />
              )}
            </Field>
          </div>

          {validationError && <ErrorNote error={new Error(validationError)} />}
          {saveMutation.isError && <ErrorNote error={saveMutation.error} />}
          {savedMessage && (
            <div role="status" className="rounded-control bg-success-bg px-4 py-3 text-control font-medium text-success-fg">
              {savedMessage}
            </div>
          )}
        </form>
      )}
    </Panel>
  )
}

function AnalysisMetricsPanel({
  from,
  to,
  onFromChange,
  onToChange,
}: {
  from: string
  to: string
  onFromChange: (value: string) => void
  onToChange: (value: string) => void
}) {
  const invalidRange = Boolean(from && to && from > to)

  const metricsQuery = useQuery({
    queryKey: ['admin-analysis-metrics', { from, to }],
    enabled: Boolean(from && to && !invalidRange),
    queryFn: () =>
      unwrap(
        api.GET('/v1/admin/analysis-metrics', {
          params: { query: { from, to } },
        }),
      ),
  })

  const columns: Column<MetricsRow>[] = [
    { key: 'engine', header: '엔진', render: (row) => <span className="whitespace-nowrap font-semibold text-title">{row.engine}</span> },
    { key: 'model', header: '모델', render: (row) => <span className="whitespace-nowrap">{row.model}</span> },
    { key: 'accepted', header: '채택', align: 'right', render: (row) => formatNumber(row.accepted) },
    { key: 'escalated', header: '전환', align: 'right', render: (row) => formatNumber(row.escalated) },
    { key: 'rejected', header: '거절', align: 'right', render: (row) => formatNumber(row.rejected) },
    { key: 'error', header: '실패', align: 'right', render: (row) => formatNumber(row.error) },
    { key: 'p50_ms', header: '중앙 시간', align: 'right', render: (row) => formatMs(row.p50_ms) },
    { key: 'max_ms', header: '최대 시간', align: 'right', render: (row) => formatMs(row.max_ms) },
    { key: 'cost_usd', header: '비용', align: 'right', render: (row) => formatUsd(row.cost_usd) },
  ]

  return (
    <Panel
      title="판독 지표"
      actions={
        <div className="flex flex-wrap items-end gap-2">
          <Field label="시작일" error={invalidRange ? '기간을 확인하세요' : undefined}>
            {(id) => <Input id={id} type="date" value={from} onChange={(e) => onFromChange(e.target.value)} />}
          </Field>
          <Field label="종료일">
            {(id) => <Input id={id} type="date" value={to} onChange={(e) => onToChange(e.target.value)} />}
          </Field>
        </div>
      }
    >
      {metricsQuery.isLoading && <Loading />}
      {metricsQuery.isError && <ErrorNote error={metricsQuery.error} onRetry={() => metricsQuery.refetch()} />}
      {metricsQuery.data && (
        <Table
          columns={columns}
          rows={metricsQuery.data}
          rowKey={(row) => `${row.engine}:${row.model}`}
          empty="해당 기간의 판독 지표가 없습니다"
        />
      )}
    </Panel>
  )
}

function AuditLogsPanel({
  entityFilter,
  onEntityFilterChange,
}: {
  entityFilter: string
  onEntityFilterChange: (value: string) => void
}) {
  const logsQuery = useInfiniteQuery({
    queryKey: ['admin-logs', { entity: entityFilter }],
    initialPageParam: undefined as number | undefined,
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET('/v1/admin/logs', {
          params: {
            query: {
              limit: LOG_PAGE_SIZE,
              ...(entityFilter ? { entity: entityFilter } : {}),
              ...(pageParam != null ? { before_id: pageParam } : {}),
            },
          },
        }),
      ),
    getNextPageParam: (lastPage) =>
      lastPage.length === LOG_PAGE_SIZE ? lastPage[lastPage.length - 1]?.id : undefined,
  })

  const rows = useMemo(() => logsQuery.data?.pages.flat() ?? [], [logsQuery.data])

  const columns: Column<AuditLog>[] = [
    { key: 'at', header: '시각', render: (row) => <span className="whitespace-nowrap">{formatDateTime(row.at)}</span> },
    {
      key: 'actor',
      header: '주체',
      render: (row) => (
        <div className="flex items-center gap-2">
          <Badge tone={row.actor_type === 'ADMIN' ? 'info' : row.actor_type === 'AI' ? 'warning' : 'neutral'}>
            {ACTOR_LABEL[row.actor_type]}
          </Badge>
          {row.actor_name && <span className="whitespace-nowrap">{row.actor_name}</span>}
        </div>
      ),
    },
    { key: 'action', header: '동작', render: (row) => <span className="whitespace-nowrap font-medium text-title">{row.action}</span> },
    { key: 'entity', header: '대상', render: (row) => <span className="whitespace-nowrap">{row.entity || EMPTY}</span> },
    {
      key: 'diff',
      header: '변경 내용',
      render: (row) => (
        <div className="min-w-[200px] max-w-md break-all text-control text-body">
          {row.before && <div className="text-muted">전: {summarizeDiff(row.before)}</div>}
          {row.after && <div>후: {summarizeDiff(row.after)}</div>}
          {!row.before && !row.after && EMPTY}
        </div>
      ),
    },
  ]

  return (
    <Panel
      title="변경 로그"
      actions={
        <div className="w-40">
          <Select aria-label="대상 필터" value={entityFilter} onChange={(e) => onEntityFilterChange(e.target.value)}>
            <option value="">전체 대상</option>
            <option value="trip">운행</option>
            <option value="vehicle">차량</option>
            <option value="reservation">예약</option>
            <option value="maintenance">정비</option>
            <option value="settings">설정</option>
          </Select>
        </div>
      }
    >
      {logsQuery.isLoading && <Loading />}
      {logsQuery.isError && <ErrorNote error={logsQuery.error} onRetry={() => logsQuery.refetch()} />}
      {logsQuery.data && (
        <>
          <Table columns={columns} rows={rows} rowKey={(row) => String(row.id)} empty="변경 로그가 없습니다" />
          {logsQuery.hasNextPage && (
            <div className="mt-4 flex justify-center">
              <Button disabled={logsQuery.isFetchingNextPage} onClick={() => logsQuery.fetchNextPage()}>
                {logsQuery.isFetchingNextPage ? '불러오는 중...' : '더 보기'}
              </Button>
            </div>
          )}
        </>
      )}
    </Panel>
  )
}
