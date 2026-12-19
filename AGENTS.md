# Instructions for AI Coding Agents — Myosotis × USA Squad

Before making changes, read:
1. `docs/01_Blueprint_V1.2.md`
2. `docs/02_Technical_Specification_V1.2.md`
3. `docs/03_Database_Schema_V1.2.md`

## Working rules

- Explain each step in beginner-friendly Indonesian.
- Work in small, reviewable increments. Do not generate the entire application in one pass.
- Do not change approved product decisions or architecture silently. Explain the trade-off and ask the Owner first.
- Do not invent financial figures, opening balances, sponsor details, player statistics, news facts, quotes, credentials, or integration status.
- Never use an LLM as the source of truth for balances, arithmetic, permissions, or ledger posting.
- Char may prepare transactions but must not approve or post them. Owner approval is required; approval and posting are separate.
- Ran may draft content but must not publish.
- Racha is read-only for financial data.
- Management is read-only; enforce this on the backend, not just in the UI.
- Never hard-delete posted financial records. Use reversals/adjustments and audit history.
- Do not migrate or disconnect the Owner's WhatsApp number without explicit approval.
- Never commit `.env`, API keys, passwords, access tokens, or other secrets. Keep `.env.example` placeholders only.
- Use migrations for schema changes and tests for important business rules.
- Keep docs updated when implementation changes are approved.
- Ask before destructive operations, production deployment, changing finance approval rules, or altering account integrations.

## Development process

1. Inspect the existing repository before editing.
2. State the intended small task and files to be changed.
3. Implement only that task.
4. Run relevant tests or checks.
5. Summarize what changed, what was tested, and any remaining issue.
6. Wait for the Owner's next instruction.

## First task

Do not start coding the application immediately. First inspect the repository and report:
- current folder structure,
- available tools/runtime versions,
- missing prerequisites,
- any conflicts between the documents.

Then propose the smallest safe setup task and wait for approval.
