import { ShieldCheck } from 'lucide-react'
import type { ReactNode } from 'react'

interface AppShellProps {
  status: ReactNode
  children: ReactNode
}

export function AppShell({ status, children }: AppShellProps) {
  return (
    <div className="min-h-screen bg-surface text-slate-800">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <span className="grid size-10 place-items-center rounded-xl bg-primary text-white">
              <ShieldCheck aria-hidden size={22} />
            </span>
            <div>
              <h1 className="text-lg font-semibold leading-tight text-slate-900">FinSight</h1>
              <p className="text-sm text-slate-500">Kiểm tra rủi ro thiếu tiền trước khi thanh toán</p>
            </div>
          </div>
          {status}
        </div>
      </header>
      <main className="mx-auto grid max-w-7xl gap-6 px-4 py-6 sm:px-6 lg:grid-cols-[360px_minmax(0,1fr)]">
        {children}
      </main>
    </div>
  )
}
