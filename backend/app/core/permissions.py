"""Centralized RBAC/permission definitions (Phase C).

Deny-by-default: any permission not explicitly granted is denied.
"""

from __future__ import annotations

from enum import StrEnum


class UserRole(StrEnum):
    OWNER = "owner"
    MANAGEMENT = "management"


class AgentKey(StrEnum):
    RAN = "ran"
    CHAR = "char"
    RACHA = "racha"


class Permission(StrEnum):
    # Dashboard
    DASHBOARD_EXECUTIVE_READ = "dashboard.executive.read"

    # Finance (sensitive / raw / mutation)
    FINANCE_RAW_READ = "finance.raw.read"
    FINANCE_CONTRACT_SENSITIVE_READ = "finance.contract_sensitive.read"
    FINANCE_DRAFT_CREATE = "finance.draft.create"
    FINANCE_DRAFT_UPDATE = "finance.draft.update"
    FINANCE_APPROVE = "finance.approve"
    FINANCE_POST = "finance.post"
    FINANCE_REVERSE = "finance.reverse"
    FINANCE_CONFIG_MANAGE = "finance.config.manage"

    # AI / internal ops
    AI_USAGE_READ = "ai.usage.read"
    AI_CHAT_INTERNAL_ACCESS = "ai.chat.internal.access"
    AI_COMMAND_EXECUTE = "ai.command.execute"

    # Reports / content / tasks
    REPORT_INTERNAL_READ = "report.internal.read"
    CONTENT_DRAFT_CREATE = "content.draft.create"
    CONTENT_DRAFT_UPDATE = "content.draft.update"
    CONTENT_PUBLISH = "content.publish"
    TASK_MANAGE = "task.manage"

    # Admin
    USER_MANAGE = "user.manage"
    ROLE_MANAGE = "role.manage"
    SETTINGS_MANAGE = "settings.manage"
    INTEGRATION_MANAGE = "integration.manage"
    AGENT_CONFIG_MANAGE = "agent.config.manage"
    AI_BUDGET_MANAGE = "ai.budget.manage"


# Explicit allowlist only. Unknown roles get no permissions.
ROLE_PERMISSIONS: dict[str, frozenset[Permission]] = {
    UserRole.OWNER.value: frozenset({p for p in Permission}),
    # Management: read-only finance visibility (no mutation/approve/config/sensitive-contract).
    UserRole.MANAGEMENT.value: frozenset(
        {
            Permission.DASHBOARD_EXECUTIVE_READ,
            Permission.FINANCE_RAW_READ,
        }
    ),
}


def normalize_role(role: str | None) -> str:
    if not isinstance(role, str):
        return ""
    return role.strip().lower()


def is_known_role(role: str | None) -> bool:
    return normalize_role(role) in ROLE_PERMISSIONS


def permissions_for_role(role: str | None) -> frozenset[Permission]:
    normalized = normalize_role(role)
    return ROLE_PERMISSIONS.get(normalized, frozenset())


def role_has_permission(role: str | None, permission: Permission) -> bool:
    if not isinstance(permission, Permission):
        return False
    return permission in permissions_for_role(role)
