"""Explicit Supabase schema creation and non-destructive SQLite data import.

From backend/: python -m app.store.migrate [--sqlite /absolute/path/lantern.db]
DATABASE_URL must be set privately in the environment or the root .env.
"""
from __future__ import annotations

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

import psycopg
from psycopg import sql

from app.config import settings
from app.store.db import postgres_options

KEYS = {
    "stories": ("id",), "events": ("id",), "ai_reads": ("story_id", "tier"),
    "reports": ("kind", "key"), "calendar": ("id",), "watchlists": ("name",),
    "kv": ("key",), "source_health": ("source",),
}


def apply_schema(url: str) -> None:
    migration = Path(__file__).with_name("migrations") / "001_supabase.sql"
    with psycopg.connect(url, **postgres_options(url)) as target:
        # Serialize concurrent migration attempts without retaining session state.
        target.execute("SELECT pg_advisory_xact_lock(1818324596)")
        target.execute(migration.read_text(), prepare=False)


def import_sqlite(source: Path, url: str) -> dict[str, int]:
    """Verify/import every source row atomically; conflicts never overwrite data.

    The source is read-only and held in one snapshot. Repeating the import is
    safe when existing rows agree. A differing row rolls back the entire import.
    Returned counts include already-present rows verified against the source.
    Stop the old app before running to include its final writes in the snapshot.
    """
    source = Path(source).resolve(strict=True)
    counts = {}
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as origin:
        origin.row_factory = sqlite3.Row
        origin.execute("BEGIN")
        tables = {r[0] for r in origin.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "events" not in tables or "watchlists" not in tables:
            raise ValueError("Source is not a Lantern SQLite database")
        with psycopg.connect(url, **postgres_options(url)) as target:
            for table, keys in KEYS.items():
                if table not in tables:
                    continue
                rows = origin.execute(f'SELECT * FROM "{table}"')
                columns = [d[0] for d in rows.description]
                identifiers = sql.SQL(",").join(map(sql.Identifier, columns))
                insert = sql.SQL("INSERT INTO lantern.{} ({}) VALUES ({}) ON CONFLICT ({}) DO NOTHING").format(
                    sql.Identifier(table), identifiers,
                    sql.SQL(",").join(sql.Placeholder() for _ in columns),
                    sql.SQL(",").join(map(sql.Identifier, keys)),
                )
                select = sql.SQL("SELECT {} FROM lantern.{} WHERE {}").format(
                    identifiers, sql.Identifier(table),
                    sql.SQL(" AND ").join(sql.SQL("{}=%s").format(sql.Identifier(k)) for k in keys),
                )
                counts[table] = 0
                for row in rows:
                    target.execute(insert, tuple(row))
                    actual = target.execute(select, tuple(row[k] for k in keys)).fetchone()
                    if actual != tuple(row):
                        raise ValueError(f"Existing {table} row differs from SQLite; import rolled back")
                    counts[table] += 1
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sqlite", type=Path, help="Import an existing SQLite file after creating the schema")
    args = parser.parse_args()
    if not settings.database_url:
        parser.error("Set DATABASE_URL (or POSTGRES_URL) to the Supabase Postgres connection string")
    # Validate the source before doing any remote work.
    if args.sqlite and not args.sqlite.is_file():
        parser.error("SQLite source file does not exist")
    try:
        apply_schema(settings.database_url)
        counts = import_sqlite(args.sqlite, settings.database_url) if args.sqlite else None
    except (psycopg.Error, ValueError, OSError) as error:
        # Driver error details may contain connection metadata; never print a URL.
        raise SystemExit(f"Migration failed ({type(error).__name__}); no source data was modified") from None
    print("Lantern Postgres schema is ready.")
    if counts is not None:
        for table, count in counts.items():
            print(f"{table}: {count} source rows imported or verified")


if __name__ == "__main__":
    main()
