-- Who's watching, behind POST /api/watching (functions/api/watching.ts), in the same D1 database as the reports.
-- Create it once:
--   npx wrangler d1 execute rewind-reports --remote --file watching-schema.sql
-- Nothing about a viewer is kept: rows are cleared ten minutes after they were last seen.
CREATE TABLE IF NOT EXISTS watching (
    key     TEXT PRIMARY KEY,   -- hash of the address hash and the tab's random id
    address TEXT NOT NULL,      -- salted hash of the sender's IP and the day: no address is kept
    preset  TEXT NOT NULL,      -- preset_0…
    channel INTEGER NOT NULL,   -- 1 to 5
    seen    INTEGER NOT NULL    -- the last beat (seconds since the epoch, UTC)
);
CREATE INDEX IF NOT EXISTS watching_now ON watching (preset, seen);
CREATE INDEX IF NOT EXISTS watching_from ON watching (address, seen);
