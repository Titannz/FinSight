import {
  Area,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ReferenceLine,
  Tooltip,
  XAxis,
  YAxis,
  type TooltipContentProps,
} from 'recharts'
import { formatAxisUsd, formatUsd } from '../../models/formatters'
import type { BalancePoint } from '../../models/riskViewModel'

const NO_PAYMENT = '#64748b'
const WITH_PAYMENT = '#a50064'
const DANGER = '#dc2626'

function ChartTooltip({ active, payload }: TooltipContentProps) {
  const point = payload?.[0]?.payload as BalancePoint | undefined
  if (!active || !point) return null
  const rows = [
    { name: 'Nếu chi', color: WITH_PAYMENT, value: point.withPayment, band: point.withPaymentBand },
    { name: 'Không chi', color: NO_PAYMENT, value: point.noPayment, band: point.noPaymentBand },
  ]
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3 text-xs shadow-md">
      <p className="mb-1.5 font-semibold text-slate-800">{point.label}</p>
      {rows.map((row) => (
        <p key={row.name} className="tabular-nums text-slate-600">
          <span className="font-medium" style={{ color: row.color }}>
            {row.name}: {formatUsd(row.value)}
          </span>
          {row.band[0] !== row.band[1] && (
            <span className="text-slate-500">
              {' '}
              (P05 {formatUsd(row.band[0])} · P95 {formatUsd(row.band[1])})
            </span>
          )}
        </p>
      ))}
    </div>
  )
}

export function BalanceChart({ points }: { points: BalancePoint[] }) {
  return (
    <figure data-testid="balance-chart" className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
      <figcaption className="mb-3">
        <span className="block text-sm font-semibold text-slate-900">Số dư cuối ngày dự báo (USD)</span>
        <span className="block text-xs text-slate-500">
          Đường là dự báo điểm, dải màu là khoảng P05–P95 của các kịch bản mô phỏng. Điểm đầu là số dư
          ngay sau quyết định ở cuối ngày D.
        </span>
      </figcaption>
      <ComposedChart
        responsive
        data={points}
        margin={{ top: 8, right: 12, bottom: 0, left: 4 }}
        style={{ width: '100%', height: 300 }}
      >
        <CartesianGrid stroke="#e2e8f0" strokeDasharray="3 3" vertical={false} />
        <XAxis dataKey="label" tick={{ fontSize: 12, fill: '#64748b' }} tickLine={false} axisLine={{ stroke: '#cbd5e1' }} />
        <YAxis tickFormatter={formatAxisUsd} tick={{ fontSize: 12, fill: '#64748b' }} tickLine={false} axisLine={false} width={64} />
        <Tooltip content={ChartTooltip} />
        <Legend wrapperStyle={{ fontSize: 12 }} />
        <ReferenceLine
          y={0}
          ifOverflow="extendDomain"
          stroke={DANGER}
          strokeDasharray="4 4"
          label={{ value: '0 USD', position: 'insideBottomLeft', fill: DANGER, fontSize: 11 }}
        />
        <Area
          dataKey="noPaymentBand"
          name="Không chi: P05–P95"
          stroke="none"
          fill={NO_PAYMENT}
          fillOpacity={0.12}
          isAnimationActive={false}
          legendType="square"
        />
        <Area
          dataKey="withPaymentBand"
          name="Nếu chi: P05–P95"
          stroke="none"
          fill={WITH_PAYMENT}
          fillOpacity={0.14}
          isAnimationActive={false}
          legendType="square"
        />
        <Line
          dataKey="noPayment"
          name="Không chi"
          stroke={NO_PAYMENT}
          strokeWidth={2}
          dot={{ r: 3 }}
          isAnimationActive={false}
        />
        <Line
          dataKey="withPayment"
          name="Nếu chi"
          stroke={WITH_PAYMENT}
          strokeWidth={2.5}
          dot={{ r: 3 }}
          isAnimationActive={false}
        />
      </ComposedChart>
    </figure>
  )
}
