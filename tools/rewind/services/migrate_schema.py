"""The `migrate-schema` command: bring the database's schema up to date, after a backup."""
import sys

from ..config import DATABASE
from ..store import migrations


def run(show_plan=False, yes=False):
    try:
        migrations.migrate_schema(DATABASE.path, show_plan=show_plan, yes=yes)
    except migrations.CannotMigrate as e:
        sys.exit(str(e))
