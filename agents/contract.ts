type JsonObject = Record<string, unknown>;

function object(value: unknown): JsonObject {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    throw new Error("Expected an object in the AI 1 result");
  }
  return value as JsonObject;
}

function numeric(fields: JsonObject, field: string, min = -Infinity, max = Infinity): number {
  const value = fields[field];
  if (typeof value !== "number" || !Number.isFinite(value) || value < min || value > max) {
    throw new Error(`Invalid AI 1 number: ${field}`);
  }
  return value;
}

function flag(fields: JsonObject, key: string): boolean {
  const value = fields[key];
  if (typeof value !== "boolean") throw new Error(`Invalid AI 1 flag: ${key}`);
  return value;
}

/** Read the decision-relevant projection of section 8. Additional engine fields are allowed. */
export function parseAi1Result(value: unknown) {
  const raw = object(value);
  const { status } = raw;
  if (status !== "ok" && status !== "balance_unavailable" && status !== "insufficient_history"
      && status !== "artifact_unavailable") {
    throw new Error(`Unknown AI 1 status: ${String(status)}`);
  }
  if (raw.currency !== "USD") throw new Error("Expected AI 1 currency USD");
  if (!Array.isArray(raw.reasons)) throw new Error("Expected AI 1 reasons array");
  const reasons = raw.reasons.map((entry: unknown) => {
    const { code, message } = object(entry);
    if (typeof code !== "string" || typeof message !== "string") throw new Error("Invalid AI 1 reason");
    return { code, message };
  });

  const currency = raw.currency;
  if (status !== "ok") {
    if (raw.scenarios !== null || raw.risk_change !== null) throw new Error("Expected null risk data");
    const missing = { currency, reasons, scenarios: null, risk_change: null } as const;
    if (status === "balance_unavailable") return { ...missing, status } as const;
    if (status === "artifact_unavailable") return { ...missing, status } as const;
    const days = numeric(object(raw.forecast), "required_history_days", 1);
    if (!Number.isSafeInteger(days)) throw new Error("Expected whole required_history_days");
    return { ...missing, status, forecast: { required_history_days: days } } as const;
  }

  const scenarios = object(raw.scenarios);
  const before = object(scenarios.no_payment);
  const after = object(scenarios.with_payment);
  const change = object(raw.risk_change);
  const flags = object(raw.evaluation_flags);
  const probability = (scenario: JsonObject) => numeric(scenario, "prob_any_eod_negative_7d", 0, 1);
  return {
    status, currency, reasons,
    opening_balance: { value_usd: numeric(object(raw.opening_balance), "value_usd") },
    payment: { amount_usd: numeric(object(raw.payment), "amount_usd", 0) },
    scenarios: {
      no_payment: { prob_any_eod_negative_7d: probability(before) },
      with_payment: {
        prob_any_eod_negative_7d: probability(after),
        min_eod_balance_7d_p05_usd: numeric(after, "min_eod_balance_7d_p05_usd"),
        negative_immediately_after_decision: flag(after, "negative_immediately_after_decision"),
      },
    },
    risk_change: {
      prob_any_eod_negative_7d_increase_pp: numeric(change, "prob_any_eod_negative_7d_increase_pp", 0, 100),
    },
    evaluation_flags: {
      horizon_validated: flag(flags, "horizon_validated"),
      as_of_weekday_evaluated: flag(flags, "as_of_weekday_evaluated"),
      forecast_out_of_sample: flag(flags, "forecast_out_of_sample"),
      risk_residuals_precede_as_of: flag(flags, "risk_residuals_precede_as_of"),
    },
  } as const;
}

/** Discriminated union inferred from the single JSON boundary above. */
export type Ai1Result = ReturnType<typeof parseAi1Result>;
