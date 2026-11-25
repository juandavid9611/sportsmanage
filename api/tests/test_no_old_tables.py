"""Architecture guard (remove-tour-term R2.8): app code no longer reads the old event tables or their switches.

Only the migration package (which opens the old tables itself), the archived one-offs and the moto fixture that
mirrors the infra stack until R5 may still name them."""
import pathlib
import re
import subprocess

API = pathlib.Path(__file__).resolve().parent.parent
OLD_NAMES = re.compile(
    r"(?<![A-Z_])(TOUR_TABLE_NAME|CALENDAR_TABLE_NAME|CLUB_MATCH_TABLE_NAME|EVENT_TABLE_NAME"
    r"|EVENTS_API_SHADOW|EVENTS_API|EVENT_READS|LINEUP_MIRROR)(?![A-Z_])")
ALLOWED_DIRS = ("migrations/event_migration/", "migrations/archive/", "tests/migrations/", "docs/")
ALLOWED_FILES = {"tests/finance/conftest.py", "tests/test_no_old_tables.py", "tests/test_no_tour_term.py"}


def tracked_files():
    out = subprocess.run(["git", "ls-files"], cwd=API, capture_output=True, text=True, check=True).stdout
    return [f for f in out.split() if not f.startswith(ALLOWED_DIRS) and f not in ALLOWED_FILES]


def test_no_file_outside_the_migration_and_archive_names_the_old_tables_or_switches():
    hits = []
    for name in tracked_files():
        path = API / name
        if not path.is_file() or path.suffix not in (".py", ".md", ".json", ".yml", ".yaml", ".toml", ".cfg", ".txt"):
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if OLD_NAMES.search(line):
                hits.append(f"{name}:{number}: {line.strip()}")
    assert not hits, "\n".join(hits)
