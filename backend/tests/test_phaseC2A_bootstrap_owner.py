from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import verify_password


def _run_cli(args: list[str], env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    backend = Path(__file__).resolve().parents[1]
    e = os.environ.copy()
    # Keep test-safe defaults from conftest.
    e.setdefault("DB_NAME", "myosotis_usa_squad_test")
    e.setdefault("DATABASE_URL", "")
    if env:
        e.update(env)
    return subprocess.run(
        [sys.executable, "scripts/bootstrap_owner.py", *args],
        cwd=str(backend),
        env=e,
        capture_output=True,
        text=True,
        timeout=60,
    )


def _owner_rows(test_engine):
    with Session(test_engine) as db:
        return db.execute(text("SELECT username, role, is_active, password_hash FROM users WHERE role='owner'")).fetchall()


def test_bootstrap_creates_owner_in_test_db(test_engine):
    env = {"DB_NAME": "myosotis_usa_squad_test", "DATABASE_URL": "", "BOOTSTRAP_OWNER_PW": "Pass!12345"}
    r = _run_cli(["--yes", "--username", "owner_c2a", "--display-name", "Owner C2A", "--password-env", "BOOTSTRAP_OWNER_PW"], env)
    assert r.returncode == 0, r.stdout + "\n" + r.stderr
    assert "OK: Owner bootstrap created in myosotis_usa_squad_test." in r.stdout
    assert "username=owner_c2a" in r.stdout
    assert "Pass!12345" not in r.stdout
    assert "Pass!12345" not in r.stderr
    rows = _owner_rows(test_engine)
    assert len(rows) == 1
    assert rows[0][0] == "owner_c2a"
    assert rows[0][1] == "owner"
    assert rows[0][2] is True
    assert rows[0][3].startswith("$argon2")
    assert verify_password("Pass!12345", rows[0][3]) is True


def test_rejects_main_db_name():
    r = _run_cli(["--yes", "--username", "x", "--display-name", "X", "--password-env", "PW"], {"DB_NAME": "myosotis_usa_squad", "DATABASE_URL": "", "PW": "Pass!12345"})
    assert r.returncode != 0
    assert "myosotis_usa_squad_test" in (r.stderr + r.stdout)
    assert "Pass!12345" not in r.stdout
    assert "Pass!12345" not in r.stderr


def test_rejects_unexpected_db_name():
    r = _run_cli(["--yes", "--username", "x", "--display-name", "X", "--password-env", "PW"], {"DB_NAME": "some_other_db", "DATABASE_URL": "", "PW": "Pass!12345"})
    assert r.returncode != 0
    assert "Refusing to run" in (r.stderr + r.stdout)


def test_rejects_ambiguous_database_url():
    r = _run_cli(["--yes", "--username", "x", "--display-name", "X", "--password-env", "PW"], {"DB_NAME": "myosotis_usa_squad_test", "DATABASE_URL": "postgresql://user:pass@localhost/db", "PW": "Pass!12345"})
    assert r.returncode != 0
    assert "DATABASE_URL" in (r.stderr + r.stdout)
    assert "pass@localhost" not in (r.stderr + r.stdout)


def test_rejects_wrong_alembic_revision(test_engine):
    # Temporarily set wrong revision; restore after.
    with test_engine.begin() as conn:
        conn.execute(text("UPDATE alembic_version SET version_num='0004_phaseF_ai_db_foundation'"))
    try:
        r = _run_cli(["--yes", "--username", "owner_wrongrev", "--display-name", "Owner", "--password-env", "PW"], {"DB_NAME": "myosotis_usa_squad_test", "DATABASE_URL": "", "PW": "Pass!12345"})
        assert r.returncode != 0
        assert "Alembic revision" in (r.stderr + r.stdout)
        rows = _owner_rows(test_engine)
        assert len(rows) == 0
    finally:
        with test_engine.begin() as conn:
            conn.execute(text("UPDATE alembic_version SET version_num='0005_f2_user_mgmt_schema'"))


def test_rejects_existing_active_owner(test_engine):
    env = {"DB_NAME": "myosotis_usa_squad_test", "DATABASE_URL": "", "PW": "Pass!12345"}
    r1 = _run_cli(["--yes", "--username", "owner_first", "--display-name", "Owner First", "--password-env", "PW"], env)
    assert r1.returncode == 0, r1.stderr
    r2 = _run_cli(["--yes", "--username", "owner_second", "--display-name", "Owner Second", "--password-env", "PW"], env)
    assert r2.returncode != 0
    assert "active Owner already exists" in (r2.stderr + r2.stdout)
    rows = _owner_rows(test_engine)
    assert len(rows) == 1
    assert rows[0][0] == "owner_first"


def test_rejects_duplicate_username(test_engine):
    # create a non-owner with same username target? easier: create owner then try again with different username blocked by active-owner rule.
    # For duplicate username specifically, insert a management user first.
    with test_engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO users (id, username, password_hash, display_name, role, is_active)
            VALUES (gen_random_uuid(), 'taken_name', '$argon2id$v=19$m=65536,t=3,p=2$c2FsdHNhbHQ$c29tZWhhc2g', 'Taken', 'management', TRUE)
        """))
    r = _run_cli(["--yes", "--username", "taken_name", "--display-name", "Owner", "--password-env", "PW"], {"DB_NAME": "myosotis_usa_squad_test", "DATABASE_URL": "", "PW": "Pass!12345"})
    assert r.returncode != 0
    assert "Username already exists" in (r.stderr + r.stdout)
    rows = _owner_rows(test_engine)
    assert len(rows) == 0


def test_rejects_short_password(test_engine):
    r = _run_cli(["--yes", "--username", "owner_short", "--display-name", "Owner", "--password-env", "PW"], {"DB_NAME": "myosotis_usa_squad_test", "DATABASE_URL": "", "PW": "short"})
    assert r.returncode != 0
    assert "at least 8" in (r.stderr + r.stdout)
    rows = _owner_rows(test_engine)
    assert len(rows) == 0


def test_repeated_execution_does_not_modify_existing_owner(test_engine):
    env = {"DB_NAME": "myosotis_usa_squad_test", "DATABASE_URL": "", "PW": "Pass!12345"}
    r1 = _run_cli(["--yes", "--username", "owner_repeat", "--display-name", "Owner Repeat", "--password-env", "PW"], env)
    assert r1.returncode == 0, r1.stderr
    before = _owner_rows(test_engine)[0]
    r2 = _run_cli(["--yes", "--username", "owner_repeat2", "--display-name", "Owner Repeat2", "--password-env", "PW"], env)
    assert r2.returncode != 0
    after = _owner_rows(test_engine)[0]
    assert before == after


def test_requires_yes_confirmation(test_engine):
    r = _run_cli(["--username", "owner_noyes", "--display-name", "Owner", "--password-env", "PW"], {"DB_NAME": "myosotis_usa_squad_test", "DATABASE_URL": "", "PW": "Pass!12345"})
    assert r.returncode != 0
    assert "Missing --yes" in (r.stderr + r.stdout)
    assert len(_owner_rows(test_engine)) == 0


def test_concurrent_bootstrap_cannot_create_multiple_active_owners(test_engine):
    import concurrent.futures
    env = {"DB_NAME": "myosotis_usa_squad_test", "DATABASE_URL": "", "PW": "Pass!12345"}
    def run_one(name):
        return _run_cli(["--yes", "--username", name, "--display-name", name, "--password-env", "PW"], env)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        futures = [ex.submit(run_one, "owner_race_a"), ex.submit(run_one, "owner_race_b")]
        results = [f.result() for f in futures]
    success = [r for r in results if r.returncode == 0]
    failed = [r for r in results if r.returncode != 0]
    assert len(success) == 1
    assert len(failed) == 1
    rows = _owner_rows(test_engine)
    assert len(rows) == 1
    # no password leak
    for r in results:
        assert "Pass!12345" not in r.stdout
        assert "Pass!12345" not in r.stderr
