"""The `migrate-schema` command: bring the database's schema up to date, after a backup.

A data-changing migration whose answer needs the library (which the store can't import) has its apply/plan passed in
here as a hook, {number: (apply(conn), plan(conn))}. Only 24 is left: corrections 5-22 were retired (17 Nov 2026).
"""
import sys

from ..config import DATABASE
from ..library.steps import hand_lists_import
from ..store import migrations

HOOKS = {
    24: (hand_lists_import.apply_move, hand_lists_import.plan_move),
}


def run(show_plan=False, yes=False):
    try:
        migrations.migrate_schema(DATABASE.path, show_plan=show_plan, yes=yes, hooks=HOOKS)
    except migrations.CannotMigrate as e:
        sys.exit(str(e))
