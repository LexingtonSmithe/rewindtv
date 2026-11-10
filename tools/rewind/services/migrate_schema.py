"""The `migrate-schema` command: bring the database's schema up to date, after a backup.

The data-changing migrations (title-matching R4.4, R6.8, and R3.5/R4's backlog consolidation) work their answers out
from stored data alone, through a library step (the back-fill, or `consolidate` for migration 8); the store can't
import the library, so the apply/plan for those migrations are passed in here as hooks, {number: (apply(conn),
plan(conn))}.
"""
import sys

from ..config import DATABASE
from ..library.steps import (
    backfill,
    consolidate,
    hand_lists_import,
    sibling_correction,
    title_values_import,
    upload_excludes_import,
    wikipedia_seed,
)
from ..store import migrations

HOOKS = {
    5: (backfill.apply_language, backfill.plan_language),
    6: (backfill.apply_checks, backfill.plan_checks),
    8: (consolidate.apply_consolidate, consolidate.plan_consolidate),
    11: (wikipedia_seed.apply_seed, wikipedia_seed.plan_seed),
    13: (sibling_correction.apply_sibling_check, sibling_correction.plan_sibling_check),
    18: (title_values_import.apply_move, title_values_import.plan_move),
    22: (upload_excludes_import.apply_move, upload_excludes_import.plan_move),
    24: (hand_lists_import.apply_move, hand_lists_import.plan_move),
}


def run(show_plan=False, yes=False):
    try:
        migrations.migrate_schema(DATABASE.path, show_plan=show_plan, yes=yes, hooks=HOOKS)
    except migrations.CannotMigrate as e:
        sys.exit(str(e))
