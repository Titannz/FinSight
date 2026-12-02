import type { ForecastRow } from '../../models/riskViewModel'

interface ForecastTableProps {
  rows: ForecastRow[]
  total: string | null
  method: string | null
}

export function ForecastTable({ rows, total, method }: ForecastTableProps) {
  const withBalances = rows.some((row) => row.withPayment !== null)
  return (
    <div data-testid="forecast-table" className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2 px-4 pt-4">
        <h3 className="text-sm font-semibold text-slate-900">Dự báo 7 ngày tới</h3>
        <p className="text-sm text-slate-600">
          Tổng dòng tiền ròng:{' '}
          <span data-testid="forecast-total" className="font-semibold tabular-nums text-slate-800">
            {total}
          </span>
          {method && <span className="text-slate-400"> · mô hình {method}</span>}
        </p>
      </div>
      <div className="mt-3 overflow-x-auto">
        <table className="min-w-full text-sm">
          <thead className="bg-surface-muted text-left text-xs uppercase tracking-wide text-slate-500">
            <tr>
              <th scope="col" className="px-4 py-2 font-medium">
                Ngày
              </th>
              <th scope="col" className="px-4 py-2 text-right font-medium">
                Dòng tiền ròng
              </th>
              {withBalances && (
                <>
                  <th scope="col" className="px-4 py-2 text-right font-medium">
                    Số dư nếu không chi
                  </th>
                  <th scope="col" className="px-4 py-2 text-right font-medium">
                    Số dư nếu chi
                  </th>
                  <th scope="col" className="px-4 py-2 text-right font-medium">
                    Nếu chi: P05 … P95
                  </th>
                </>
              )}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 tabular-nums">
            {rows.map((row) => (
              <tr key={row.date}>
                <th scope="row" className="whitespace-nowrap px-4 py-2 text-left font-medium text-slate-700">
                  {row.label}
                </th>
                <td className="whitespace-nowrap px-4 py-2 text-right">{row.netCashflow}</td>
                {withBalances && (
                  <>
                    <td className="whitespace-nowrap px-4 py-2 text-right text-slate-600">{row.noPayment}</td>
                    <td
                      className={`whitespace-nowrap px-4 py-2 text-right font-medium ${
                        row.withPaymentNegative ? 'text-danger' : 'text-slate-800'
                      }`}
                    >
                      {row.withPayment}
                    </td>
                    <td className="whitespace-nowrap px-4 py-2 text-right text-xs text-slate-500">
                      {row.withPaymentRange}
                    </td>
                  </>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
