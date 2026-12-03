import { AlertTriangle, CalendarClock, CheckCircle2, PencilLine } from 'lucide-react'
import type { StatusNotice as Notice } from '../../models/riskViewModel'

interface StatusNoticeProps {
  notice: Notice
  canSelectLatestDate: boolean
  onEnterBalance: () => void
  onSelectLatestDate: () => void
}

export function StatusNotice({ notice, canSelectLatestDate, onEnterBalance, onSelectLatestDate }: StatusNoticeProps) {
  const warning = notice.tone === 'warning'
  const Icon = warning ? AlertTriangle : CheckCircle2
  return (
    <div
      role="status"
      data-testid="status-notice"
      data-status={notice.status}
      className={`flex gap-3 rounded-2xl border p-4 ${
        warning ? 'border-amber-300 bg-amber-50 text-amber-900' : 'border-success/30 bg-success/5 text-slate-800'
      }`}
    >
      <Icon aria-hidden size={20} className={`mt-0.5 shrink-0 ${warning ? 'text-amber-600' : 'text-success'}`} />
      <div className="min-w-0 space-y-2">
        <p className="font-semibold">{notice.title}</p>
        <p className="text-sm">{notice.message}</p>
        {notice.action === 'enter_balance' && (
          <button
            type="button"
            data-testid="enter-balance-btn"
            onClick={onEnterBalance}
            className="inline-flex items-center gap-1.5 rounded-lg bg-amber-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-amber-700"
          >
            <PencilLine aria-hidden size={15} />
            Nhập số dư
          </button>
        )}
        {notice.action === 'pick_later_date' && canSelectLatestDate && (
          <button
            type="button"
            data-testid="latest-date-btn"
            onClick={onSelectLatestDate}
            className="inline-flex items-center gap-1.5 rounded-lg bg-amber-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-amber-700"
          >
            <CalendarClock aria-hidden size={15} />
            Dùng ngày dữ liệu mới nhất
          </button>
        )}
      </div>
    </div>
  )
}
