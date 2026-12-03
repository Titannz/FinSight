"""User-provided goals proposed by AI 2 for the demo."""

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class UserGoals:
    """Optional goals in USD and percent, proposed by AI 2."""

    min_buffer_usd: float | None = None
    max_risk_pct: float | None = None
    savings_target_usd: float | None = None

    def __post_init__(self):
        for name in ("min_buffer_usd", "max_risk_pct", "savings_target_usd"):
            value = getattr(self, name)
            if value is None:
                continue
            try:
                valid = (isinstance(value, (int, float)) and not isinstance(value, bool)
                         and math.isfinite(value) and value >= 0)
            except OverflowError:
                valid = False
            if not valid or (name == "max_risk_pct" and value > 100):
                raise ValueError(f"Invalid goal: {name}")
