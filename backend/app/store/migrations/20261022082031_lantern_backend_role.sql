-- Apply after 001_supabase.sql using a database administrator.
-- Provision the password separately; credentials never belong in migrations.
CREATE ROLE lantern_backend NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS NOINHERIT;

GRANT USAGE ON SCHEMA lantern TO lantern_backend;
GRANT SELECT, INSERT, UPDATE ON
    lantern.events, lantern.stories, lantern.ai_reads, lantern.reports,
    lantern.calendar, lantern.watchlists, lantern.kv, lantern.source_health
    TO lantern_backend;

-- This is a single-user workbench. Only its trusted backend role gets access.
-- Browser-facing anon/authenticated roles still cannot use the private schema.
CREATE POLICY lantern_backend_access ON lantern.events
    FOR ALL TO lantern_backend USING (true) WITH CHECK (true);
CREATE POLICY lantern_backend_access ON lantern.stories
    FOR ALL TO lantern_backend USING (true) WITH CHECK (true);
CREATE POLICY lantern_backend_access ON lantern.ai_reads
    FOR ALL TO lantern_backend USING (true) WITH CHECK (true);
CREATE POLICY lantern_backend_access ON lantern.reports
    FOR ALL TO lantern_backend USING (true) WITH CHECK (true);
CREATE POLICY lantern_backend_access ON lantern.calendar
    FOR ALL TO lantern_backend USING (true) WITH CHECK (true);
CREATE POLICY lantern_backend_access ON lantern.watchlists
    FOR ALL TO lantern_backend USING (true) WITH CHECK (true);
CREATE POLICY lantern_backend_access ON lantern.kv
    FOR ALL TO lantern_backend USING (true) WITH CHECK (true);
CREATE POLICY lantern_backend_access ON lantern.source_health
    FOR ALL TO lantern_backend USING (true) WITH CHECK (true);
