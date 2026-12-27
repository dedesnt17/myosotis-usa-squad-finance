"""Tambahkan agent RAN/CHAR/RACHA ke database lokal. Aman diulang; hanya menambah.

Jalankan dari folder backend: python -m scripts.seed_agents_local
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import engine
from app.models.identity import Agent
from scripts.seed_agents_staging import AGENT_SEEDS


def main() -> None:
    settings = Settings()
    url = settings.build_database_url()
    if settings.app_env != "local" or url.host not in {"localhost", "127.0.0.1"}:
        raise SystemExit("Hanya untuk APP_ENV=local dengan database di komputer sendiri.")
    with Session(engine) as db:
        existing = set(db.execute(select(Agent.key)).scalars())
        added = [seed for seed in AGENT_SEEDS if seed["key"] not in existing]
        db.add_all(Agent(is_active=True, **seed) for seed in added)
        db.commit()
    print("ditambahkan:", ", ".join(s["key"] for s in added) or "tidak ada")


if __name__ == "__main__":
    main()
