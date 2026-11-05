"""The schema's views (contract section 3), apart from store.schema so a migration can rebuild them (migration 14)
without the store's schema and migrations importing each other. store.schema builds them with migration 1."""
import re

VIEWS = """
CREATE VIEW usable_copies AS
SELECT c.* FROM copies c JOIN media_files f ON f.id = c.media_file_id
WHERE c.replaced_by IS NULL AND c.wrong_reason IS NULL AND f.broken IS NULL AND IFNULL(f.playable, 1) = 1;

CREATE VIEW episode_availability AS
SELECT e.id AS episode_id, e.show_id,
       (SELECT COUNT(*) FROM copies c WHERE c.episode_id = e.id AND c.replaced_by IS NULL) AS copies,
       (SELECT COUNT(*) FROM usable_copies u WHERE u.episode_id = e.id) AS usable
FROM episodes e;

CREATE VIEW title_availability AS
SELECT t.id AS title_id,
       (SELECT COUNT(*) FROM copies c WHERE c.title_id = t.id AND c.replaced_by IS NULL) AS copies,
       (SELECT COUNT(*) FROM episodes e WHERE e.show_id = t.id AND e.season_number > 0 AND e.special = 0)
           AS episodes_listed,
       (SELECT COUNT(*) FROM episode_availability a JOIN episodes e ON e.id = a.episode_id
        WHERE a.show_id = t.id AND e.season_number > 0 AND e.special = 0 AND a.usable > 0) AS episodes_available,
       (SELECT COUNT(*) FROM episode_availability a WHERE a.show_id = t.id AND a.copies > 0 AND a.usable = 0)
           AS only_broken,
       EXISTS (SELECT 1 FROM usable_copies u WHERE u.title_id = t.id) AS available
FROM titles t;

CREATE VIEW season_figures AS
SELECT e.show_id, e.season_number,
       MIN(CASE WHEN e.aired IS NOT NULL THEN CAST(substr(e.aired, 1, 4) AS INTEGER) END) AS year,
       MIN(CASE WHEN e.special = 0 THEN e.aired END) AS first_aired,
       SUM(e.season_number > 0 AND e.special = 0) AS episodes_listed,
       SUM(e.season_number > 0 AND e.special = 0 AND a.usable > 0) AS episodes_available,
       SUM(e.special = 1) AS specials
FROM episodes e JOIN episode_availability a ON a.episode_id = e.id
GROUP BY e.show_id, e.season_number;

CREATE VIEW copy_scores AS
SELECT c.id AS copy_id,
       IFNULL(SUM(CASE WHEN k.result = 'agrees' THEN
           CASE WHEN ck.name = 'placing' THEN m.strength ELSE 1 END END), 0) AS agrees,
       IFNULL(SUM(k.result = 'disagrees'), 0) AS disagrees,
       IFNULL(SUM(k.result = 'unknown'), 0) AS unknown,
       IFNULL(SUM(k.result IN ('agrees', 'disagrees')), 0) AS basis,
       COUNT(k.check_id) AS total
FROM copies c
JOIN match_methods m ON m.id = c.method_id
LEFT JOIN copy_checks k ON k.copy_id = c.id
LEFT JOIN copy_check_kinds ck ON ck.id = k.check_id
GROUP BY c.id;
"""


def statements():
    """[(name, CREATE VIEW statement)] in VIEWS's order, each view after those it reads."""
    out = [s.strip() + ";" for s in VIEWS.split(";") if s.strip()]
    return [(re.match(r"CREATE VIEW (\w+)", s).group(1), s) for s in out]
