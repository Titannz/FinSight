import { Loader2, RefreshCw } from 'lucide-react'
import type { EngineState } from '../../controllers/usePaymentRiskController'
import { formatDate } from '../../models/formatters'

interface EngineStatusProps {
  engine: EngineState
  onRetry: () => void
}

export function EngineStatus({ engine, onRetry }: EngineStatusProps) {
  if (engine.status === 'loading') {
    return (
      <p data-testid="engine-status" data-state="loading" className="flex items-center gap-2 text-sm text-slate-500">
        <Loader2 aria-hidden size={16} className="animate-spin" />
        Đang kết nối API…
      </p>
    )
  }
  if (engine.status === 'error') {
    return (
      <div data-testid="engine-status" data-state="error" className="flex flex-wrap items-center gap-2 text-sm">
        <span className="size-2 rounded-full bg-danger" aria-hidden />
        <span className="text-danger" title={engine.error}>
          Không kết nối được API
        </span>
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-2 py-1 text-slate-700 hover:bg-slate-50"
        >
          <RefreshCw aria-hidden size={14} />
          Thử lại
        </button>
      </div>
    )
  }
  return (
    <p data-testid="engine-status" data-state="ready" className="flex flex-wrap items-center gap-2 text-sm text-slate-600">
      <span className="size-2 rounded-full bg-success" aria-hidden />
      <span>API sẵn sàng</span>
      <span className="text-slate-400">·</span>
      <span>dữ liệu đến {formatDate(engine.info.dataEndDate)}</span>
      <span className="text-slate-400">·</span>
      <span>hợp đồng {engine.info.contractVersion}</span>
    </p>
  )
}
