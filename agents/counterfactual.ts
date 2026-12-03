import { parseAi1Result, recommend, type Ai1Result, type Recommendation, type RiskPolicy } from "./decision";

type MissingStatus = Exclude<Ai1Result["status"], "ok">;
type Missing = { status: MissingStatus } & Record<string, unknown>;
type OkRecommendation = Extract<Recommendation, { status: "ok" }>;
type Assessment = { amountUsd: number; recommendation: OkRecommendation };

export type MaxAmountResult =
  | Missing
  | ({ found: true; calls: number; exhausted?: true } & Assessment)
  | ({ found: false; reason: "baseline_risk_too_high"; calls: number } & Assessment)
  | { found: false; reason: "monotonicity_violation"; calls: number }
  | { found: false; reason: "call_budget_exhausted"; exhausted: true; calls: number };

function cents(amount: number): number {
  const n = Math.round(amount * 100);
  if (!Number.isSafeInteger(n) || n >= 2 ** 52 || n / 100 !== amount || amount < 0) {
    throw new RangeError("Expected a non-negative USD amount representable in whole cents");
  }
  return n;
}

/** Assess the requested payment, then search the fixed account snapshot if it fails. */
export async function findMaxAffordableAmount(
  assess: (amountUsd: number) => Promise<unknown>,
  policy: RiskPolicy,
  options: { requestedAmountUsd?: number; maxCalls?: number } = {},
): Promise<MaxAmountResult> {
  const { requestedAmountUsd = 0, maxCalls = 20 } = options;
  if (!Number.isSafeInteger(maxCalls) || maxCalls < 1) throw new RangeError("Expected maxCalls >= 1");

  let candidate = cents(requestedAmountUsd);
  let balance: number | undefined;
  let best: Assessment | undefined;
  let lowestRejected = Infinity;
  let low = 0;
  let high = 0;

  for (let calls = 1; ; calls++) {
    const raw = await assess(candidate / 100);
    const parsed = parseAi1Result(raw);
    if (parsed.status !== "ok") return raw as Missing; // Preserve engine fields outside the projection.
    const recommendation = recommend(parsed, policy);
    if (recommendation.status !== "ok") throw new Error("Inconsistent recommendation status");
    const amountUsd = parsed.payment.amount_usd;
    if (amountUsd !== candidate / 100) throw new Error("AI 1 returned a different payment amount");
    if (balance === undefined) {
      balance = parsed.opening_balance.value_usd;
      high = cents(Math.max(0, balance));
    } else if (balance !== parsed.opening_balance.value_usd) {
      throw new Error("Opening balance changed during search");
    }

    const assessment = { amountUsd, recommendation };
    if (recommendation.action === "proceed" && amountUsd <= balance) {
      if (candidate > lowestRejected) return { found: false, reason: "monotonicity_violation", calls };
      best = assessment;
      if (calls === 1) return { found: true, ...best, calls };
      low = candidate + 1;
    } else {
      if (best && amountUsd < best.amountUsd) return { found: false, reason: "monotonicity_violation", calls };
      if (candidate === 0) return { found: false, reason: "baseline_risk_too_high", ...assessment, calls };
      lowestRejected = Math.min(lowestRejected, candidate);
      // Start the search over the balance range. Subsequent probes use all observed rejections.
      if (calls > 1) high = Math.min(high, lowestRejected - 1);
    }

    if (best && low > high) return { found: true, ...best, calls };
    if (calls === maxCalls) {
      return best ? { found: true, ...best, calls, exhausted: true }
        : { found: false, reason: "call_budget_exhausted", calls, exhausted: true };
    }
    // Reserve the last probe for zero if no acceptable payment has been observed.
    candidate = !best && calls + 1 === maxCalls ? 0 : low + Math.floor((high - low) / 2);
    if (candidate === lowestRejected) {
      high = lowestRejected - 1;
      candidate = low + Math.floor((high - low) / 2);
    }
  }
}
