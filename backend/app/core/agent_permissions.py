"""Agent permission policies (Phase C).

Separate from human RBAC. Deny-by-default for unknown agents/actions/fields.
No AI provider/runtime is implemented here; this is an authorization foundation.
"""

from __future__ import annotations

from enum import StrEnum


class AgentAction(StrEnum):
    # Ran
    CONTENT_DRAFT_CREATE = "content.draft.create"
    CONTENT_DRAFT_UPDATE = "content.draft.update"
    CONTENT_DRAFT_READ = "content.draft.read"
    CONTENT_PUBLISH = "content.publish"  # explicitly denied for Ran (owner approval required)

    # Char (finance draft only)
    FINANCE_DRAFT_CREATE = "finance.draft.create"
    FINANCE_DRAFT_UPDATE = "finance.draft.update"
    FINANCE_DRAFT_READ = "finance.draft.read"
    FINANCE_DATA_READ = "finance.data.read"  # scoped read for drafting
    FINANCE_APPROVE = "finance.approve"
    FINANCE_POST = "finance.post"
    FINANCE_REVERSE = "finance.reverse"
    FINANCE_LEDGER_WRITE = "finance.ledger.write"
    FINANCE_CONFIG_CHANGE = "finance.config.change"

    # Racha (finance read only + reports/forecasts/analysis artifacts)
    FINANCE_READ = "finance.read"
    REPORT_CREATE = "report.create"
    FORECAST_CREATE = "forecast.create"
    ANALYSIS_CREATE = "analysis.create"
    FINANCE_MUTATE = "finance.mutate"

    # Common / admin-ish
    SETTINGS_CHANGE = "settings.change"


class AgentDataScope(StrEnum):
    CONTENT_DRAFTS = "content_drafts"
    APPROVED_SOURCE_MATERIALS = "approved_source_materials"
    NON_FINANCE_CONVERSATIONS = "non_finance_conversations"
    NON_FINANCE_TASKS = "non_finance_tasks"

    FINANCE_MASTER_DATA = "finance_master_data"
    TRANSACTIONS = "transactions"
    OBLIGATIONS = "obligations"
    CONTRACTS = "contracts"
    BUDGETS = "budgets"
    LEDGER_BALANCES = "ledger_balances"
    FINANCIAL_SUMMARIES = "financial_summaries"
    REPORTS = "reports"
    TASKS = "tasks"


RAN_ALLOWED_ACTIONS: frozenset[AgentAction] = frozenset({
    AgentAction.CONTENT_DRAFT_CREATE,
    AgentAction.CONTENT_DRAFT_UPDATE,
    AgentAction.CONTENT_DRAFT_READ,
})

CHAR_ALLOWED_ACTIONS: frozenset[AgentAction] = frozenset({
    AgentAction.FINANCE_DRAFT_CREATE,
    AgentAction.FINANCE_DRAFT_UPDATE,
    AgentAction.FINANCE_DRAFT_READ,
    AgentAction.FINANCE_DATA_READ,
})

RACHA_ALLOWED_ACTIONS: frozenset[AgentAction] = frozenset({
    AgentAction.FINANCE_READ,
    AgentAction.REPORT_CREATE,
    AgentAction.FORECAST_CREATE,
    AgentAction.ANALYSIS_CREATE,
})

AGENT_ALLOWED_ACTIONS: dict[str, frozenset[AgentAction]] = {
    "ran": RAN_ALLOWED_ACTIONS,
    "char": CHAR_ALLOWED_ACTIONS,
    "racha": RACHA_ALLOWED_ACTIONS,
}

# Per-agent tool allowlist (foundation; no runtime executor in Phase C).
AGENT_TOOL_ALLOWLIST: dict[str, frozenset[str]] = {
    "ran": frozenset({
        "content_draft.create",
        "content_draft.update",
        "content_draft.read",
        "task.non_finance.read",
        "task.non_finance.update",
    }),
    "char": frozenset({
        "finance_draft.create_transaction",
        "finance_draft.update_transaction",
        "finance_draft.create_obligation",
        "finance_draft.create_payment",
        "finance_draft.create_reconciliation",
        "finance.read_master_data",
        "finance.read_transactions",
        "finance.read_contracts",
        "finance.read_budgets",
        "finance.read_ledger_balances",
    }),
    "racha": frozenset({
        "finance.read_summary",
        "finance.read_transactions",
        "finance.read_budgets",
        "finance.read_obligations",
        "finance.read_reports",
        "report.create",
        "forecast.create",
        "analysis.create",
        "task.read",
    }),
}

AGENT_DATA_SCOPES: dict[str, frozenset[AgentDataScope]] = {
    "ran": frozenset({
        AgentDataScope.CONTENT_DRAFTS,
        AgentDataScope.APPROVED_SOURCE_MATERIALS,
        AgentDataScope.NON_FINANCE_CONVERSATIONS,
        AgentDataScope.NON_FINANCE_TASKS,
    }),
    "char": frozenset({
        AgentDataScope.FINANCE_MASTER_DATA,
        AgentDataScope.TRANSACTIONS,
        AgentDataScope.OBLIGATIONS,
        AgentDataScope.CONTRACTS,
        AgentDataScope.BUDGETS,
        AgentDataScope.LEDGER_BALANCES,
    }),
    "racha": frozenset({
        AgentDataScope.FINANCIAL_SUMMARIES,
        AgentDataScope.TRANSACTIONS,
        AgentDataScope.BUDGETS,
        AgentDataScope.OBLIGATIONS,
        AgentDataScope.REPORTS,
        AgentDataScope.TASKS,
    }),
}

# Char may only write these transaction-draft fields through policy-validated service.
CHAR_TRANSACTION_DRAFT_ALLOWED_FIELDS: frozenset[str] = frozenset({
    "transaction_type",
    "direction",
    "transaction_date",
    "effective_at",
    "amount_idr",
    "currency",
    "description",
    "counterparty_name",
    "account_id",
    "category_id",
    "fund_id",
    "obligation_id",
    "contract_id",
    "external_reference",
    "notes",
    "source_channel",
    "attachment_ids",
})

# Fields Char must never set/mutate (owner/system controlled).
CHAR_TRANSACTION_FORBIDDEN_FIELDS: frozenset[str] = frozenset({
    "id",
    "created_by_user_id",
    "created_by_agent_id",
    "approved_by_user_id",
    "approved_at",
    "posted_by_user_id",
    "posted_at",
    "reversed_by_user_id",
    "reversed_at",
    "reversal_of_transaction_id",
    "status",
    "workflow_status",
    "approval_status",
    "ledger_entry_id",
    "posted_ledger_ids",
    "is_posted",
    "is_reversed",
    "balance",
    "balance_after",
})

# Char draft writable resources and allowed create targets.
CHAR_ALLOWED_CREATE_RESOURCES: frozenset[str] = frozenset({
    "transaction_draft",
    "obligation_draft",
    "payment_draft",
    "reconciliation_draft",
})

RACHA_ALLOWED_CREATE_RESOURCES: frozenset[str] = frozenset({
    "report",
    "forecast",
    "analysis",
})

RAN_ALLOWED_CREATE_RESOURCES: frozenset[str] = frozenset({
    "content_draft",
})


def normalize_agent_key(agent_key: str | None) -> str:
    if not isinstance(agent_key, str):
        return ""
    return agent_key.strip().lower()


def is_known_agent(agent_key: str | None) -> bool:
    return normalize_agent_key(agent_key) in AGENT_ALLOWED_ACTIONS


def agent_can_perform(agent_key: str | None, action: AgentAction) -> bool:
    if not isinstance(action, AgentAction):
        return False
    normalized = normalize_agent_key(agent_key)
    return action in AGENT_ALLOWED_ACTIONS.get(normalized, frozenset())


def agent_can_use_tool(agent_key: str | None, tool_name: str) -> bool:
    normalized = normalize_agent_key(agent_key)
    if not isinstance(tool_name, str) or not tool_name.strip():
        return False
    return tool_name in AGENT_TOOL_ALLOWLIST.get(normalized, frozenset())


def agent_can_access_scope(agent_key: str | None, scope: AgentDataScope) -> bool:
    if not isinstance(scope, AgentDataScope):
        return False
    normalized = normalize_agent_key(agent_key)
    return scope in AGENT_DATA_SCOPES.get(normalized, frozenset())
