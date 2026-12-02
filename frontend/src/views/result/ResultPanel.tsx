import { Info, Loader2, SearchCheck, XCircle } from 'lucide-react'
import { lazy, Suspense, type ReactNode } from 'react'
import type { ResultView } from '../../controllers/usePaymentRiskController'
import { ForecastTable } from './ForecastTable'
import { RiskSummary } from './RiskSummary'
import { StatusNotice } from './StatusNotice'

// Recharts is most of the bundle; load it with the first result instead of at startup.
const BalanceChart = lazy(() => import('./BalanceChart').then((m) => ({ default: m.BalanceChart })))

function ChartPlaceholder() {
  return (
    <div className="grid h-[372px] place-items-center rounded-2xl border border-slate-200 bg-white text-sm text-slate-500 shadow-sm">
      Đang tải biểu đồ…
    </div>
  )
}

interface ResultPanelProps {
  status: 'idle' | 'loading' | 'success' | 'error'
  error: string | null
  view: ResultView | null
  canSelectLatestDate: boolean
  onEnterBalance: () => void
  onSelectLatestDate: () => void
}

function Card({ children, testId }: { children: ReactNode; testId: string }) {
  return (
    <div data-testid={testId} className="flex items-start gap-3 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      {children}
    </div>
  )
}

export function ResultPanel(props: ResultPanelProps) {
  const { status, error, view } = props
  return (
    <section aria-label="Kết quả đánh giá" aria-live="polite" aria-busy={status === 'loading'} className="min-w-0 space-y-4">
      {status === 'idle' && (
        <Card testId="result-empty">
          <SearchCheck aria-hidden size={22} className="mt-0.5 shrink-0 text-primary" />
          <div className="space-y-1 text-sm text-slate-600">
            <p className="font-semibold text-slate-800">Chưa có kết quả</p>
            <p>
              Chọn một kịch bản mẫu hoặc nhập tài khoản, ngày D và số tiền rồi bấm “Đánh giá rủi ro”. Kết quả
              so sánh số dư 7 ngày tới khi không chi và khi chi.
            </p>
          </div>
        </Card>
      )}

      {status === 'loading' && (
        <Card testId="result-loading">
          <Loader2 aria-hidden size={22} className="mt-0.5 shrink-0 animate-spin text-primary" />
          <p className="text-sm text-slate-600">Đang dự báo dòng tiền và mô phỏng rủi ro…</p>
        </Card>
      )}

      {status === 'error' && (
        <div role="alert" data-testid="result-error" className="flex gap-3 rounded-2xl border border-danger/30 bg-danger/5 p-4 text-sm text-slate-800">
          <XCircle aria-hidden size={20} className="mt-0.5 shrink-0 text-danger" />
          <div>
            <p className="font-semibold text-danger">Không đánh giá được</p>
            <p className="mt-1">{error}</p>
          </div>
        </div>
      )}

      {status === 'success' && view && (
        <>
          <div className="space-y-1">
            <p data-testid="result-request" className="text-sm font-medium text-slate-700">
              {view.request}
            </p>
            <p className="text-sm text-slate-500">
              Số dư đầu kỳ:{' '}
              <span data-testid="opening-balance" className="font-medium text-slate-700">
                {view.openingBalance ?? 'chưa có'}
              </span>
            </p>
          </div>
          <StatusNotice
            notice={view.notice}
            canSelectLatestDate={props.canSelectLatestDate}
            onEnterBalance={props.onEnterBalance}
            onSelectLatestDate={props.onSelectLatestDate}
          />
          {view.summary && <RiskSummary summary={view.summary} />}
          {view.chart.length > 0 && (
            <Suspense fallback={<ChartPlaceholder />}>
              <BalanceChart points={view.chart} />
            </Suspense>
          )}
          {view.rows.length > 0 && (
            <ForecastTable rows={view.rows} total={view.total} method={view.assessment.forecast?.method ?? null} />
          )}
          {view.caveats.length > 0 && (
            <div data-testid="caveats" className="rounded-2xl border border-slate-200 bg-white p-4 text-sm shadow-sm">
              <p className="flex items-center gap-2 font-semibold text-slate-800">
                <Info aria-hidden size={16} className="text-slate-500" />
                Giới hạn cần nêu khi dùng kết quả
              </p>
              <ul className="mt-2 list-disc space-y-1 pl-6 text-slate-600">
                {view.caveats.map((caveat) => (
                  <li key={caveat}>{caveat}</li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
    </section>
  )
}
