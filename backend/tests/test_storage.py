"""Storage contracts, run against SQLite and a disposable PostgreSQL database.

Set LANTERN_TEST_DATABASE_URL only to a disposable database: these tests clear
the tables in its lantern schema. Application DATABASE_URL is never used.
"""
import os
import sqlite3
import subprocess
import sys
from dataclasses import replace

import pytest

from app.pipeline.ingest import ingest
from app.services import watchlists
from app.store import db


@pytest.fixture(params=["sqlite", "postgres"])
def store(request, tmp_path, monkeypatch):
    url = ""
    if request.param == "postgres":
        url = os.getenv("LANTERN_TEST_DATABASE_URL", "")
        if not url:
            pytest.skip("LANTERN_TEST_DATABASE_URL is not set")
        from app.store.migrate import apply_schema
        apply_schema(url)
        apply_schema(url)  # schema migration must be safe to rerun
    db.close()
    monkeypatch.setattr(db, "settings", replace(db.settings, database_url=url, db_path=tmp_path / "test.db"))
    db.initialize()
    for table in ("events", "stories", "ai_reads", "reports", "calendar", "watchlists", "kv", "source_health"):
        db.execute(f"DELETE FROM {table}")
    yield request.param
    db.close()


def test_watchlists_update_without_duplicate_rows(store):
    watchlists.put("co", ["US:NVDA", "US:NVDA", "HK:00700"])
    watchlists.put("co", ["CN:600519"])
    assert watchlists.get("co") == ["CN:600519"]
    assert db.one("SELECT count(*) AS n FROM watchlists")["n"] == 1


def test_cache_roundtrips_unicode_and_millisecond_timestamps(store, monkeypatch):
    monkeypatch.setattr(db, "now_ms", lambda: 1792656000000)
    db.kv_set("quote", {"name": "英伟达", "price": 123.45}, "source", 60)
    assert db.kv_get("quote") == ({"name": "英伟达", "price": 123.45}, "source", 1792656000000)
    monkeypatch.setattr(db, "now_ms", lambda: 1792656060001)
    assert db.kv_get("quote") is None
    assert db.kv_get("quote", allow_stale=True)[0]["name"] == "英伟达"


def test_health_upserts_preserve_counts(store):
    db.health("provider", True)
    db.health("provider", False, "upstream down")
    db.health("provider", True)
    row = db.one("SELECT * FROM source_health WHERE source=?", ("provider",))
    assert (row["ok_count"], row["fail_count"], row["last_error"]) == (2, 1, "upstream down")
    assert row["last_ok"] > 2**31


def test_story_clustering_keeps_latest_timestamp_and_dedupes(store):
    now = db.now_ms()
    event = {"source": "test", "source_id": "1", "kind": "news", "published_at": now,
             "title": "Fed holds interest rates steady today", "markets": ["US"]}
    assert ingest([event], publish=False) == 1
    assert ingest([{**event, "source_id": "2", "published_at": now - 1000,
                    "title": "Fed holds interest rates steady again"}], publish=False) == 1
    assert ingest([event], publish=False) == 0
    stories = db.query("SELECT * FROM stories")
    assert len(stories) == 1
    assert (stories[0]["last_seen"], stories[0]["event_count"]) == (now, 2)


def test_sql_values_cannot_change_query_and_like_keeps_percent(store):
    value = "what? 100% ' OR 1=1 --"
    db.kv_set(value, ["真实数据"], None, 60)
    assert db.kv_get(value)[0] == ["真实数据"]
    assert db.query("SELECT key FROM kv WHERE key LIKE ?", ("%100%",)) == [{"key": value}]


def test_sqlite_import_is_repeatable_and_preserves_existing_data(store, tmp_path):
    if store != "postgres":
        pytest.skip("imports target PostgreSQL")
    from app.store.migrate import import_sqlite
    source = tmp_path / "source.db"
    with sqlite3.connect(source) as conn:
        conn.executescript(db.SCHEMA)
        conn.execute("INSERT INTO watchlists(name,items) VALUES(?,?)", ("co", '["US:NVDA"]'))
        conn.execute("INSERT INTO kv(key,value,fetched_at,expires_at) VALUES(?,?,?,?)",
                     ("imported", '{"zh":"中文"}', 1792656000000, 1792656060000))
    db.kv_set("keep", "existing", None, 60)
    counts = import_sqlite(source, db.settings.database_url)
    assert counts["watchlists"] == 1 and counts["kv"] == 1
    import_sqlite(source, db.settings.database_url)
    assert watchlists.get("co") == ["US:NVDA"]
    assert db.one("SELECT fetched_at FROM kv WHERE key=?", ("imported",))["fetched_at"] == 1792656000000
    assert db.kv_get("keep")[0] == "existing"
    # A differing destination row must fail and roll back, never overwrite it.
    watchlists.put("co", ["HK:00700"])
    with sqlite3.connect(source) as conn:
        conn.execute("INSERT INTO stories(id,first_seen,last_seen,headline) VALUES(?,?,?,?)",
                     ("must-rollback", 1792656000000, 1792656000000, "new story"))
    with pytest.raises(ValueError, match="watchlists"):
        import_sqlite(source, db.settings.database_url)
    assert watchlists.get("co") == ["HK:00700"]
    assert db.one("SELECT id FROM stories WHERE id=?", ("must-rollback",)) is None


def test_postgres_tables_are_private_and_have_rls(store):
    if store != "postgres":
        pytest.skip("Postgres schema permissions")
    rows = db.query("SELECT c.relname, c.relrowsecurity FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                    "WHERE n.nspname=? AND c.relkind='r'", ("lantern",))
    assert {row["relname"] for row in rows} == {
        "events", "stories", "ai_reads", "reports", "calendar", "watchlists", "kv", "source_health",
    }
    assert all(row["relrowsecurity"] for row in rows)


def test_api_watchlists_survive_application_restart(store, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setenv("LANTERN_NO_POLLERS", "1")
    with TestClient(app) as client:
        result = client.put("/api/v1/watchlists/co", json=["nvda", "0700.HK", "nvda"])
        assert result.status_code == 200
        assert result.json() == ["US:NVDA", "HK:00700"]
    with TestClient(app) as client:
        result = client.get("/api/v1/watchlists")
        assert result.status_code == 200
        assert result.json()["co"] == ["US:NVDA", "HK:00700"]


def test_vercel_refuses_ephemeral_sqlite(tmp_path):
    result = subprocess.run(
        [sys.executable, "-c", "from app.store import db; db.conn()"],
        env={**os.environ, "VERCEL": "1", "DATABASE_URL": "", "POSTGRES_URL": "",
             "LANTERN_DB": str(tmp_path / "not-created.db")}, capture_output=True, text=True,
    )
    assert result.returncode != 0
    assert "DATABASE_URL" in result.stderr
    assert not (tmp_path / "not-created.db").exists()


def test_vercel_import_does_not_initialize_desktop_tdx():
    result = subprocess.run([sys.executable, "-c", "import app.main,sys,newsradar,tempfile; "
                             "assert 'mootdx' not in sys.modules; "
                             "assert newsradar.CACHE_DIR.startswith(tempfile.gettempdir())"],
                            env={**os.environ, "VERCEL": "1"}, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_cloud_job_lease_survives_restart_and_expires(store, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from app import scheduler
    monkeypatch.setattr(db, "now_ms", lambda: 1792656000000)
    with ThreadPoolExecutor(max_workers=4) as pool:
        claims = list(pool.map(lambda _: scheduler.claim_job("cls"), range(4)))
    tokens = [t for t in claims if t]
    assert len(tokens) == 1
    db.close()  # a second instance must see the persisted lease
    assert scheduler.claim_job("cls") is None
    monkeypatch.setattr(db, "now_ms", lambda: 1792656330001)
    replacement = scheduler.claim_job("cls")
    assert replacement and replacement != tokens[0]
    scheduler.finish_job("cls", tokens[0], 60, {"lastRun": 1})
    assert scheduler.claim_job("cls") is None  # stale worker cannot release a new lease
    scheduler.finish_job("cls", replacement, 60, {"lastRun": db.now_ms(), "items": 3})
    assert scheduler.status_snapshot()["cls"]["items"] == 3


def test_cloud_poll_requires_secret_and_runs_once(store, monkeypatch):
    from fastapi.testclient import TestClient
    from app import scheduler
    from app.main import app
    calls = []
    monkeypatch.setenv("LANTERN_NO_POLLERS", "1")
    monkeypatch.setenv("CRON_SECRET", "test-only-secret")
    monkeypatch.setattr(scheduler, "job_specs", lambda: [("cls", lambda: 10, lambda: calls.append(1) or 2, 0)])
    with TestClient(app) as client:
        path = "/api/internal/poll?job=cls"
        assert client.post(path).status_code == 401
        assert client.post(path, headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert not calls
        headers = {"Authorization": "Bearer test-only-secret"}
        assert client.post(path, headers=headers).json()["state"] == "ran"
        assert client.post(path, headers=headers).json()["state"] == "skipped"
        assert len(calls) == 1
        assert client.post("/api/internal/poll?job=unknown", headers=headers).status_code == 422
        assert client.get("/api/v1/status").json()["pollers"]["cls"]["items"] == 2
    monkeypatch.delenv("CRON_SECRET")
    with TestClient(app) as client:
        assert client.post(path, headers=headers).status_code == 503


def test_cloud_research_queue_is_persistent_and_retries(store, monkeypatch):
    from app import cloud_tasks
    calls = []
    monkeypatch.setattr(db, "now_ms", lambda: 1792656000000)
    assert cloud_tasks.enqueue("deep", "story-1", {"story_id": "story-1"})
    assert not cloud_tasks.enqueue("deep", "story-1", {"story_id": "story-1"})
    db.close()
    def fail(kind, args):
        raise RuntimeError("temporary failure")
    monkeypatch.setattr(cloud_tasks, "perform", fail)
    with pytest.raises(RuntimeError):
        cloud_tasks.run_one()
    assert cloud_tasks.run_one() == 0
    monkeypatch.setattr(db, "now_ms", lambda: 1792656060001)
    monkeypatch.setattr(cloud_tasks, "perform", lambda kind, args: calls.append((kind, args)))
    assert cloud_tasks.run_one() == 1
    assert cloud_tasks.run_one() == 0
    assert calls == [("deep", {"story_id": "story-1"})]


def test_cloud_hard_timeout_does_not_block_other_research(store, monkeypatch):
    from app import cloud_tasks
    now = 1792656000000
    monkeypatch.setattr(db, "now_ms", lambda: now)
    cloud_tasks.enqueue("deep", "slow", {"story_id": "slow"})
    def timeout(kind, args):
        raise SystemExit("simulate instance termination without an exception handler")
    monkeypatch.setattr(cloud_tasks, "perform", timeout)
    for _ in range(3):
        with pytest.raises(SystemExit):
            cloud_tasks.run_one()
        assert cloud_tasks.run_one() == 0
        now += 330001
    assert cloud_tasks.run_one() == 0
    assert db.one("SELECT source FROM kv WHERE key='task:deep:slow'")["source"] == "task_failed"
    cloud_tasks.enqueue("deep", "next", {"story_id": "next"})
    monkeypatch.setattr(cloud_tasks, "perform", lambda *_: None)
    assert cloud_tasks.run_one() == 1
