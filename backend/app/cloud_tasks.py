"""Persistent research requests, drained one at a time by the leased research poller."""
from app.store import db


def enqueue(kind: str, identity: str, args: dict) -> bool:
    now = db.now_ms()
    return bool(db.execute(
        "INSERT INTO kv(key,value,source,fetched_at,expires_at) VALUES(?,?,?,?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value, source=excluded.source, "
        "fetched_at=excluded.fetched_at, expires_at=excluded.expires_at "
        "WHERE kv.source='task_done' OR (kv.source='task_failed' AND kv.expires_at<=?)",
        (f"task:{kind}:{identity}", db.dumps({"kind": kind, "args": args, "attempts": 0}),
         "task_pending", now, now, now),
    ))


def perform(kind: str, args: dict) -> None:
    if kind == "deep":
        from app.enrich.worker import deep_read
        if not db.one("SELECT 1 FROM ai_reads WHERE story_id=? AND tier='deep'", (args["story_id"],)):
            deep_read(args["story_id"])
    elif kind == "industry":
        from app.services.industry import _pack
        _pack(args["ind"], args["mkt"])
    else:
        raise ValueError("Unknown research task")


def run_one() -> int:
    # The scheduler's research lease serializes consumers across all instances.
    row = db.one("SELECT key,value FROM kv WHERE source='task_pending' AND expires_at<=? "
                 "ORDER BY fetched_at LIMIT 1", (db.now_ms(),))
    if not row:
        return 0
    task = db.loads(row["value"])
    if task["attempts"] >= 3:
        db.execute("UPDATE kv SET source='task_failed',expires_at=? WHERE key=?",
                   (db.now_ms() + 3600_000, row["key"]))
        return 0
    # Count before starting: hard timeouts cannot run Python exception handlers.
    task["attempts"] += 1
    db.execute("UPDATE kv SET value=?,expires_at=? WHERE key=?",
               (db.dumps(task), db.now_ms() + 330_000, row["key"]))
    try:
        perform(task["kind"], task["args"])
    except Exception:
        failed = task["attempts"] >= 3
        db.execute("UPDATE kv SET value=?,source=?,expires_at=? WHERE key=?",
                   (db.dumps(task), "task_failed" if failed else "task_pending",
                    db.now_ms() + (3600_000 if failed else 60_000), row["key"]))
        raise
    db.execute("UPDATE kv SET source='task_done',expires_at=? WHERE key=?", (db.now_ms(), row["key"]))
    return 1
