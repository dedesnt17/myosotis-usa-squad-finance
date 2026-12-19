"""Phase F AI budget policy constants (Owner-approved).

F1-A foundation only: constants/policy metadata. No pricing guesses.
All cost calculations must use validated pricing + validated FX source (future step).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AIBudgetPolicy:
    currency: str = "IDR"
    monthly_budget_idr: int = 100_000
    internal_hard_cap_idr: int = 80_000
    reserve_idr: int = 20_000
    warning_1_idr: int = 50_000
    warning_2_idr: int = 70_000
    scope: str = "global_workspace"


AI_BUDGET_POLICY = AIBudgetPolicy()
