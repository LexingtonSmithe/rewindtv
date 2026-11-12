-- The D1 database behind POST /api/report (functions/api/report.ts). Create it once:
--   npx wrangler d1 create rewind-reports            (then put its database_id in wrangler.toml)
--   npx wrangler d1 execute rewind-reports --remote --file reports-schema.sql
-- tools/rewind/reports.py pulls the rows (by n, in order) and acts on them.
CREATE TABLE IF NOT EXISTS reports (
    n                INTEGER PRIMARY KEY AUTOINCREMENT,
    id               TEXT NOT NULL,     -- archive.org identifier
    file             TEXT NOT NULL,     -- the video file within it
    profile          TEXT NOT NULL,     -- classic, alex...
    channel          INTEGER NOT NULL,  -- 1 to 5, within the profile; 0 from the VCR (profile "vhs")
    report           TEXT NOT NULL,     -- "reason:detail" (broken:freezes, nsfw:gore… see src/lib/reports.ts);
                                        -- before November 2026 a reason alone (broken, not_as_listed, poor_quality,
                                        -- nsfw, freezing, too_loud)
    video_timestamp  REAL NOT NULL,     -- seconds into the file
    report_timestamp TEXT NOT NULL,     -- when it arrived (ISO, UTC)
    reporter         TEXT NOT NULL      -- salted hash of the sender's IP and the day: no address is kept
);
-- One report of a video per sender per day (the hash changes daily)
CREATE UNIQUE INDEX IF NOT EXISTS one_each ON reports (reporter, id, file);
CREATE INDEX IF NOT EXISTS by_sender ON reports (reporter, report_timestamp);
CREATE INDEX IF NOT EXISTS by_time ON reports (report_timestamp);
