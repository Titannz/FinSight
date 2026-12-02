import { describe, expect, it } from "vitest";
import { parseAi1Result, recommend } from "../agents/decision";
import ok from "./fixtures/ok.json";
import missingBalance from "./fixtures/balance_unavailable.json";
import shortHistory from "./fixtures/insufficient_history.json";
import missingForecast from "./fixtures/artifact_unavailable.json";
import missingCalibration from "./fixtures/artifact_unavailable_partial_forecast.json";

describe("recommend", () => {
  it("accepts a typed engine response with extra fields directly", () => {
    const parsed = parseAi1Result(missingBalance);
    if (parsed.status !== "balance_unavailable") throw new Error("Expected balance_unavailable");
    const result = { ...parsed, contract_version: missingBalance.contract_version };
    expect(recommend(result).action).toBe("need_balance");
  });

  it("uses both simulated risks, the reported change in pp and the paid scenario's P05", () => {
    const result = recommend(parseAi1Result(ok));
    expect(result).toEqual({
      status: "ok", action: "caution", reasons: [],
      message: "Theo mô phỏng, xác suất có ngày số dư cuối ngày âm trong tuần dự báo tăng từ 0,0% lên 6,3%, tức 6,3 điểm phần trăm. Khi thanh toán, phân vị thứ năm của số dư cuối ngày thấp nhất là −6,41 USD.",
      figures: {
        scenarios: {
          no_payment: { prob_any_eod_negative_7d: 0 },
          with_payment: { prob_any_eod_negative_7d: 0.063, min_eod_balance_7d_p05_usd: -6.41 },
        },
        risk_change: { prob_any_eod_negative_7d_increase_pp: 6.3 },
      },
    });
  });

  it("requests a confirmed balance even when a cashflow forecast is available", () => {
    expect(recommend(parseAi1Result(missingBalance))).toEqual({
      status: "balance_unavailable", action: "need_balance", reasons: missingBalance.reasons,
      message: "Vui lòng nhập số dư đã xác nhận tại cuối ngày đánh giá để xem tác động của khoản chi.",
      figures: null,
    });
  });

  it("abstains when history is short and reads the minimum from the forecast", () => {
    expect(recommend(parseAi1Result(shortHistory))).toEqual({
      status: "insufficient_history", action: null, reasons: shortHistory.reasons,
      message: "Chưa đủ lịch sử giao dịch để đánh giá khoản chi. Cần tối thiểu 28 ngày.",
      figures: { forecast: { required_history_days: 28 } },
    });
    const changed = { ...shortHistory, forecast: { ...shortHistory.forecast, required_history_days: 35 } };
    expect(recommend(parseAi1Result(changed)).message).toContain("35 ngày");
  });

  it.each([missingForecast, missingCalibration])("abstains for $reasons.0.code", raw => {
    expect(recommend(parseAi1Result(raw))).toEqual({
      status: "artifact_unavailable", action: null, figures: null, reasons: raw.reasons,
      message: "Chưa thể đánh giá rủi ro đáng tin cậy tại ngày này vì quá trình huấn luyện, chọn phương pháp dự báo hoặc hiệu chỉnh mô hình đã dùng dữ liệu sau ngày đánh giá.",
    });
  });

  it.each([
    { safeIncreasePp: 7, cautionIncreasePp: 9, action: "proceed" },
    { safeIncreasePp: 2, cautionIncreasePp: 9, action: "caution" },
    { safeIncreasePp: 2, cautionIncreasePp: 5, action: "avoid" },
  ])("applies the supplied thresholds ($action)", ({ safeIncreasePp, cautionIncreasePp, action }) => {
    expect(recommend(parseAi1Result(ok), { safeIncreasePp, cautionIncreasePp, maxAbsoluteRiskPct: 10 }).action).toBe(action);
  });

  it("does not proceed when absolute risk is high despite a small increase", () => {
    const raw = { ...ok, scenarios: { ...ok.scenarios,
      no_payment: { ...ok.scenarios.no_payment, prob_any_eod_negative_7d: 0.4 },
      with_payment: { ...ok.scenarios.with_payment, prob_any_eod_negative_7d: 0.41 },
    }, risk_change: { prob_any_eod_negative_7d_increase_pp: 1 } };
    expect(recommend(parseAi1Result(raw)).action).toBe("caution");
  });

  it.each([-1, 101, NaN, Infinity])("rejects invalid absolute risk threshold %s", (value) => {
    expect(() => recommend(parseAi1Result(ok), {
      safeIncreasePp: 2, cautionIncreasePp: 10, maxAbsoluteRiskPct: value,
    })).toThrow(new RangeError("Expected 0 ≤ safeIncreasePp ≤ cautionIncreasePp ≤ 100 and 0 ≤ maxAbsoluteRiskPct ≤ 100"));
  });

  it("retains and validates the opening balance and payment amount", () => {
    const parsed = parseAi1Result(ok);
    if (parsed.status !== "ok") throw new Error("Expected ok");
    expect(parsed.opening_balance.value_usd).toBe(1284.81);
    expect(parsed.payment.amount_usd).toBe(500);
    expect(() => parseAi1Result({ ...ok, opening_balance: { value_usd: null } })).toThrow();
    expect(() => parseAi1Result({ ...ok, payment: { amount_usd: -1 } })).toThrow();
  });

  it("overrides proceed if payment immediately makes the balance negative", () => {
    const raw = { ...ok, scenarios: { ...ok.scenarios, with_payment: {
      ...ok.scenarios.with_payment, balance_after_decision_usd: -0.01, negative_immediately_after_decision: true,
    } } };
    const result = recommend(parseAi1Result(raw), { safeIncreasePp: 7, cautionIncreasePp: 10, maxAbsoluteRiskPct: 10 });
    expect(result.action).toBe("avoid");
    expect(result.message).toContain("Số dư sẽ âm ngay sau khi thanh toán.");
  });

  it("preserves precision, Vietnamese grouping and the mathematical minus sign", () => {
    const raw = { ...ok, scenarios: { ...ok.scenarios, with_payment: {
      ...ok.scenarios.with_payment, prob_any_eod_negative_7d: 0.0631, min_eod_balance_7d_p05_usd: -1234.56,
    } }, risk_change: { prob_any_eod_negative_7d_increase_pp: 6.31 } };
    const result = recommend(parseAi1Result(raw));
    expect(result.message).toContain("tăng từ 0,0% lên 6,31%, tức 6,31 điểm phần trăm");
    expect(result.message).toContain("−1.234,56 USD");
  });

  it("describes unchanged risk and surfaces the evaluation limit for that day", () => {
    const raw = { ...ok, scenarios: { ...ok.scenarios, with_payment: ok.scenarios.no_payment },
      risk_change: { prob_any_eod_negative_7d_increase_pp: 0 },
      evaluation_flags: { ...ok.evaluation_flags, as_of_weekday_evaluated: false } };
    const result = recommend(parseAi1Result(raw));
    expect(result.message).toContain("giữ ở mức 0,0% trong cả hai phương án");
    expect(result.message).toContain("Thứ trong tuần của ngày đánh giá chưa được kiểm chứng chính thức.");
  });

  it("explains that training or method selection used later outcomes when the forecast was not ready", () => {
    const raw = { ...ok, evaluation_flags: { ...ok.evaluation_flags, forecast_out_of_sample: false } };
    expect(recommend(parseAi1Result(raw)).message)
      .toContain("Quá trình huấn luyện hoặc chọn phương pháp dự báo đã dùng dữ liệu sau ngày đánh giá.");
  });

  it("rejects a new engine status at both the type and JSON boundaries", () => {
    const parsed = parseAi1Result(ok);
    // @ts-expect-error An untyped JS caller can supply an unknown status at runtime.
    expect(() => recommend({ ...parsed, status: "new_status" })).toThrow("Unknown AI 1 status");
    expect(() => parseAi1Result({ ...ok, status: "new_status" })).toThrow("Unknown AI 1 status");
  });

  it("rejects missing risk figures instead of treating them as zero", () => {
    expect(() => parseAi1Result({ ...ok, risk_change: {} })).toThrow("prob_any_eod_negative_7d_increase_pp");
    expect(() => parseAi1Result({ ...ok, scenarios: null })).toThrow(Error);
  });
});
