import { describe, expect, it, vi } from "vitest";
import { findMaxAffordableAmount } from "../agents/counterfactual";
import { parseAi1Result, recommend } from "../agents/decision";
import ok from "./fixtures/ok.json";
import missing from "./fixtures/balance_unavailable.json";
import short from "./fixtures/insufficient_history.json";
import missingForecast from "./fixtures/artifact_unavailable.json";
import missingCalibration from "./fixtures/artifact_unavailable_partial_forecast.json";

const policy = { safeIncreasePp: 2, cautionIncreasePp: 10, maxAbsoluteRiskPct: 10 };
const balance = 10.24;

function response(amount: number, boundary = 3.71, baseline = 0) {
  const increase = amount > boundary ? 3 : 0;
  return {
    ...ok,
    payment: { ...ok.payment, amount_usd: amount },
    opening_balance: { ...ok.opening_balance, value_usd: balance },
    scenarios: {
      no_payment: { ...ok.scenarios.no_payment, prob_any_eod_negative_7d: baseline },
      with_payment: {
        ...ok.scenarios.with_payment, prob_any_eod_negative_7d: baseline + increase / 100,
        negative_immediately_after_decision: amount > balance, min_eod_balance_7d_p05_usd: -amount,
      },
    },
    risk_change: { prob_any_eod_negative_7d_increase_pp: increase },
  };
}

describe("findMaxAffordableAmount", () => {
  it.each([0, 0.01, 3.71, 10.23, 10.24])("finds the exact boundary %s within the binary search bound", async boundary => {
    const assess = vi.fn(async (amount: number) => response(amount, boundary));
    const result = await findMaxAffordableAmount(assess, policy, { requestedAmountUsd: 12 });
    expect(result).toEqual({
      found: true, amountUsd: boundary, calls: assess.mock.calls.length,
      recommendation: recommend(parseAi1Result(response(boundary, boundary)), policy),
    });
    expect(assess.mock.calls[0]).toEqual([12]);
    expect(assess.mock.calls.slice(1).every(([a]) => a <= balance)).toBe(true);
    expect(assess.mock.calls).toContainEqual([boundary]);
    expect(assess.mock.calls.length).toBeLessThanOrEqual(Math.ceil(Math.log2(balance * 100)) + 2);
  });

  it.each([undefined, 1.25])("returns an acceptable first assessment immediately (%s)", async requestedAmountUsd => {
    const assess = vi.fn(async (a: number) => response(a));
    expect(await findMaxAffordableAmount(assess, policy, { requestedAmountUsd }))
      .toMatchObject({ found: true, amountUsd: requestedAmountUsd ?? 0, calls: 1 });
    expect(assess.mock.calls).toEqual([[requestedAmountUsd ?? 0]]);
  });

  it("returns the actual zero-payment figures for excessive baseline risk", async () => {
    const assess = vi.fn(async (a: number) => response(a, 3.71, 0.4));
    const result = await findMaxAffordableAmount(assess, policy, { requestedAmountUsd: 5 });
    expect(result).toEqual({ found: false, reason: "baseline_risk_too_high", amountUsd: 0,
      recommendation: recommend(parseAi1Result(response(0, 3.71, 0.4)), policy), calls: assess.mock.calls.length });
    expect(assess.mock.calls.at(-1)).toEqual([0]);
  });

  it.each([missing, short])("returns the original $status response", async raw => {
    const assess = vi.fn(async () => raw);
    expect(await findMaxAffordableAmount(assess, policy)).toBe(raw);
    expect(assess).toHaveBeenCalledTimes(1);
  });

  it.each([missingForecast, missingCalibration])("stops at $reasons.0.code without a recommendation", async raw => {
    const assess = vi.fn().mockResolvedValue(raw);
    const requestedAmountUsd = raw.payment.amount_usd;
    const result = await findMaxAffordableAmount(assess, policy, { requestedAmountUsd });
    expect(result).toBe(raw);
    expect(result).not.toHaveProperty("recommendation");
    expect(assess.mock.calls).toEqual([[requestedAmountUsd]]);
  });

  it("returns the best tested amount when the budget runs out", async () => {
    const assess = vi.fn(async (a: number) => response(a, 7));
    const result = await findMaxAffordableAmount(assess, policy, { requestedAmountUsd: 10, maxCalls: 3 });
    expect(result).toEqual({ found: true, exhausted: true, amountUsd: 5.12, calls: 3,
      recommendation: recommend(parseAi1Result(response(5.12, 7)), policy) });
    expect(assess.mock.calls).toHaveLength(3);
  });

  it("does not invent a baseline if only the rejected request fits the budget", async () => {
    expect(await findMaxAffordableAmount(async a => response(a), policy, { requestedAmountUsd: 10, maxCalls: 1 }))
      .toEqual({ found: false, reason: "call_budget_exhausted", calls: 1, exhausted: true });
  });

  it("rejects an observed proceed above a smaller rejected request", async () => {
    const assess = vi.fn(async (a: number) => response(a, a === 1 ? 0 : 7));
    expect(await findMaxAffordableAmount(assess, policy, { requestedAmountUsd: 1 }))
      .toMatchObject({ found: false, reason: "monotonicity_violation", calls: 2 });
  });
});
