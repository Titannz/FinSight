import { parseAi1Result, type Ai1Result } from "./contract";

export { parseAi1Result, type Ai1Result };

export interface RiskPolicy {
  safeIncreasePp: number;
  cautionIncreasePp: number;
  maxAbsoluteRiskPct: number;
}

// PLACEHOLDERS for the demo. The team has not approved these thresholds.
const defaultPolicy: RiskPolicy = { safeIncreasePp: 2, cautionIncreasePp: 10, maxAbsoluteRiskPct: 10 };

type Ok = Extract<Ai1Result, { status: "ok" }>;
type RiskFigures = {
  scenarios: {
    no_payment: Ok["scenarios"]["no_payment"];
    with_payment: Omit<Ok["scenarios"]["with_payment"], "negative_immediately_after_decision">;
  };
  risk_change: Ok["risk_change"];
};

export type Recommendation = { message: string; reasons: Ai1Result["reasons"] } & (
  | { status: "ok"; action: "proceed" | "caution" | "avoid"; figures: RiskFigures }
  | { status: "balance_unavailable"; action: "need_balance"; figures: null }
  | { status: "artifact_unavailable"; action: null; figures: null }
  | { status: "insufficient_history"; action: null; figures: { forecast: { required_history_days: number } } }
);

// AI 1 serializes probabilities to four decimal places and percentage-point changes to two.
const percent = new Intl.NumberFormat("vi-VN", {
  style: "percent", minimumFractionDigits: 1, maximumFractionDigits: 2,
});
const points = new Intl.NumberFormat("vi-VN", { minimumFractionDigits: 1, maximumFractionDigits: 2 });
const money = new Intl.NumberFormat("vi-VN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

function decide(increase: number, absoluteRiskPct: number, immediate: boolean, policy: RiskPolicy) {
  const { safeIncreasePp, cautionIncreasePp, maxAbsoluteRiskPct } = policy;
  if (!Number.isFinite(safeIncreasePp) || !Number.isFinite(cautionIncreasePp)
      || !Number.isFinite(maxAbsoluteRiskPct) || safeIncreasePp < 0
      || cautionIncreasePp < safeIncreasePp || cautionIncreasePp > 100
      || maxAbsoluteRiskPct < 0 || maxAbsoluteRiskPct > 100) {
    throw new RangeError("Expected 0 ≤ safeIncreasePp ≤ cautionIncreasePp ≤ 100 and 0 ≤ maxAbsoluteRiskPct ≤ 100");
  }
  if (immediate || increase > cautionIncreasePp) return "avoid";
  if (increase > safeIncreasePp || absoluteRiskPct > maxAbsoluteRiskPct) return "caution";
  return "proceed";
}

const limitations = {
  horizon_validated: "Kỳ dự báo này chưa được kiểm chứng.",
  as_of_weekday_evaluated: "Thứ trong tuần của ngày đánh giá chưa được kiểm chứng chính thức.",
  forecast_out_of_sample: "Quá trình huấn luyện hoặc chọn phương pháp dự báo đã dùng dữ liệu sau ngày đánh giá.",
  risk_residuals_precede_as_of: "Kho sai số mô phỏng có dữ liệu sau ngày đánh giá.",
} satisfies Record<keyof Ok["evaluation_flags"], string>;

/** Compare the two scenarios from AI 1 without loading a model or calling Python. */
export function recommend(result: Ai1Result, policy: RiskPolicy = defaultPolicy): Recommendation {
  const input = parseAi1Result(result);
  const { status, reasons } = input;
  switch (status) {
    case "artifact_unavailable":
      return {
        status, reasons, action: null, figures: null,
        message: "Chưa thể đánh giá rủi ro đáng tin cậy tại ngày này vì quá trình huấn luyện, chọn phương pháp dự báo hoặc hiệu chỉnh mô hình đã dùng dữ liệu sau ngày đánh giá.",
      };
    case "balance_unavailable":
      return {
        status, reasons, action: "need_balance", figures: null,
        message: "Vui lòng nhập số dư đã xác nhận tại cuối ngày đánh giá để xem tác động của khoản chi.",
      };
    case "insufficient_history": {
      const figures = { forecast: input.forecast };
      const days = figures.forecast.required_history_days.toLocaleString("vi-VN");
      return {
        status, reasons, action: null, figures,
        message: `Chưa đủ lịch sử giao dịch để đánh giá khoản chi. Cần tối thiểu ${days} ngày.`,
      };
    }
    case "ok": {
      const { negative_immediately_after_decision: immediate, ...after } = input.scenarios.with_payment;
      const figures = {
        scenarios: { no_payment: input.scenarios.no_payment, with_payment: after },
        risk_change: input.risk_change,
      };
      const beforeRisk = percent.format(figures.scenarios.no_payment.prob_any_eod_negative_7d);
      const afterRisk = percent.format(after.prob_any_eod_negative_7d);
      const increase = figures.risk_change.prob_any_eod_negative_7d_increase_pp;
      const comparison = increase === 0 && beforeRisk === afterRisk
        ? `giữ ở mức ${afterRisk} trong cả hai phương án`
        : `tăng từ ${beforeRisk} lên ${afterRisk}, tức ${points.format(increase)} điểm phần trăm`;
      const minimum = money.format(after.min_eod_balance_7d_p05_usd).replace("-", "−");
      const sentences = [
        `Theo mô phỏng, xác suất có ngày số dư cuối ngày âm trong tuần dự báo ${comparison}.`,
        `Khi thanh toán, phân vị thứ năm của số dư cuối ngày thấp nhất là ${minimum} USD.`,
      ];
      if (immediate) sentences.push("Số dư sẽ âm ngay sau khi thanh toán.");
      for (const key of Object.keys(limitations) as (keyof typeof limitations)[]) {
        if (!input.evaluation_flags[key]) sentences.push(limitations[key]);
      }
      return { status, reasons, action: decide(increase, after.prob_any_eod_negative_7d * 100, immediate, policy), figures, message: sentences.join(" ") };
    }
    default: {
      const exhaustive: never = input;
      throw new Error(`Unsupported AI 1 result: ${String(exhaustive)}`);
    }
  }
}
