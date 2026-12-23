"""Unit tests for AI budget policy (no DB)."""

from decimal import Decimal

from app.core.ai_budget_policy import AI_BUDGET_POLICY
from app.services.ai_runtime_service import BudgetSnapshot, _budget_warnings


def _snap(spent: str, *, hard_cap: int = 80_000) -> BudgetSnapshot:
    spent_dec = Decimal(spent)
    remaining = Decimal(hard_cap) - spent_dec
    if remaining < 0:
        remaining = Decimal("0")
    return BudgetSnapshot(
        monthly_budget_idr=100_000,
        hard_cap_idr=hard_cap,
        reserve_idr=20_000,
        warning_1_idr=50_000,
        warning_2_idr=70_000,
        spent_idr=spent_dec,
        remaining_to_hard_cap_idr=remaining,
        pricing_validated=True,
        pricing_source="test",
    )


def test_owner_budget_policy_values() -> None:
    assert AI_BUDGET_POLICY.monthly_budget_idr == 100_000
    assert AI_BUDGET_POLICY.warning_1_idr == 50_000
    assert AI_BUDGET_POLICY.warning_2_idr == 70_000
    assert AI_BUDGET_POLICY.internal_hard_cap_idr == 80_000
    assert AI_BUDGET_POLICY.reserve_idr == 20_000
    # Reserve is outside hard cap (not usable by agents).
    assert AI_BUDGET_POLICY.monthly_budget_idr - AI_BUDGET_POLICY.internal_hard_cap_idr == AI_BUDGET_POLICY.reserve_idr


def test_warning_threshold_boundaries() -> None:
    assert _budget_warnings(_snap("0")) == []
    assert _budget_warnings(_snap("49999.99")) == []
    assert _budget_warnings(_snap("50000")) == ["warning_50000"]
    assert _budget_warnings(_snap("69999.99")) == ["warning_50000"]
    assert _budget_warnings(_snap("70000")) == ["warning_70000"]
    assert _budget_warnings(_snap("79999.99")) == ["warning_70000"]


def test_hard_stop_and_reserve_boundary() -> None:
    # At hard cap: blocked (>= hard cap). Reserve (20k) remains untouched.
    at_cap = _snap("80000")
    assert at_cap.spent_idr >= Decimal(at_cap.hard_cap_idr)
    assert at_cap.remaining_to_hard_cap_idr == Decimal("0")
    assert (Decimal(at_cap.monthly_budget_idr) - at_cap.spent_idr) == Decimal(at_cap.reserve_idr)

    over_cap = _snap("80001")
    assert over_cap.spent_idr >= Decimal(over_cap.hard_cap_idr)
    assert over_cap.remaining_to_hard_cap_idr == Decimal("0")

    just_under = _snap("79999.99")
    assert just_under.spent_idr < Decimal(just_under.hard_cap_idr)
    assert just_under.remaining_to_hard_cap_idr == Decimal("0.01")
