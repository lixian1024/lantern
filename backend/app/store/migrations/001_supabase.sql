-- Lantern's private server-side tables. Millisecond timestamps require BIGINT.
-- JSON stays TEXT to preserve the existing backend API and LIKE queries.
CREATE SCHEMA IF NOT EXISTS lantern;
REVOKE ALL ON SCHEMA lantern FROM PUBLIC;

CREATE TABLE IF NOT EXISTS lantern.events (
    id TEXT PRIMARY KEY,
    story_id TEXT,
    kind TEXT NOT NULL,
    source TEXT NOT NULL,
    source_url TEXT,
    published_at BIGINT NOT NULL,
    received_at BIGINT NOT NULL,
    markets TEXT NOT NULL DEFAULT '[]',
    title TEXT NOT NULL,
    body TEXT,
    lang TEXT,
    symbols TEXT NOT NULL DEFAULT '[]',
    content_hash TEXT UNIQUE,
    impact INTEGER,
    ai_comment TEXT,
    enrich_state TEXT NOT NULL DEFAULT 'pending',
    industries TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS ix_events_pub ON lantern.events(published_at DESC);
CREATE INDEX IF NOT EXISTS ix_events_story ON lantern.events(story_id);
CREATE INDEX IF NOT EXISTS ix_events_enrich ON lantern.events(enrich_state);

CREATE TABLE IF NOT EXISTS lantern.stories (
    id TEXT PRIMARY KEY,
    first_seen BIGINT NOT NULL,
    last_seen BIGINT NOT NULL,
    headline TEXT NOT NULL,
    markets TEXT NOT NULL DEFAULT '[]',
    symbols TEXT NOT NULL DEFAULT '[]',
    impact INTEGER,
    sentiment TEXT,
    event_count INTEGER NOT NULL DEFAULT 1,
    shingles TEXT
);
CREATE INDEX IF NOT EXISTS ix_stories_last ON lantern.stories(last_seen DESC);

CREATE TABLE IF NOT EXISTS lantern.ai_reads (
    story_id TEXT NOT NULL,
    tier TEXT NOT NULL,
    payload TEXT NOT NULL,
    model TEXT,
    prompt_version TEXT,
    created_at BIGINT NOT NULL,
    PRIMARY KEY (story_id, tier)
);

CREATE TABLE IF NOT EXISTS lantern.reports (
    kind TEXT NOT NULL,
    key TEXT NOT NULL,
    status TEXT NOT NULL,
    payload TEXT,
    created_at BIGINT NOT NULL,
    PRIMARY KEY (kind, key)
);

CREATE TABLE IF NOT EXISTS lantern.calendar (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    market TEXT NOT NULL,
    title TEXT NOT NULL,
    scheduled_at BIGINT NOT NULL,
    source TEXT NOT NULL,
    payload TEXT
);
CREATE INDEX IF NOT EXISTS ix_calendar_at ON lantern.calendar(scheduled_at);

CREATE TABLE IF NOT EXISTS lantern.watchlists (
    name TEXT PRIMARY KEY,
    items TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS lantern.kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    source TEXT,
    fetched_at BIGINT NOT NULL,
    expires_at BIGINT NOT NULL
);

CREATE TABLE IF NOT EXISTS lantern.source_health (
    source TEXT PRIMARY KEY,
    ok_count INTEGER NOT NULL DEFAULT 0,
    fail_count INTEGER NOT NULL DEFAULT 0,
    last_ok BIGINT,
    last_error TEXT,
    last_error_at BIGINT
);

-- No client-facing policies: only trusted backend database roles access these.
ALTER TABLE lantern.events ENABLE ROW LEVEL SECURITY;
ALTER TABLE lantern.stories ENABLE ROW LEVEL SECURITY;
ALTER TABLE lantern.ai_reads ENABLE ROW LEVEL SECURITY;
ALTER TABLE lantern.reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE lantern.calendar ENABLE ROW LEVEL SECURITY;
ALTER TABLE lantern.watchlists ENABLE ROW LEVEL SECURITY;
ALTER TABLE lantern.kv ENABLE ROW LEVEL SECURITY;
ALTER TABLE lantern.source_health ENABLE ROW LEVEL SECURITY;
