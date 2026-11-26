"""Guard of the retired term "booker" (plan participation-fold-in D9 and P2, docs/NAMING.md): no tracked API file says
it (identifiers, comments, strings, schema fields, test names) outside the allowlist below. The per-person facts of
an event are participations (attendance, call-up, stats); the API wire after P2 never says the term."""
import pathlib
import re
import subprocess

API = pathlib.Path(__file__).resolve().parent.parent
DETECT = re.compile(r"(?i)booker")
# References to this guard by its file name are not the term.
STOP = re.compile(r"test_no_booker_term\.py")
# path prefix -> until when it may still say the term
ALLOWED = {
    "migrations/participation_fold/": "C + 30 days (the fold reads the frozen event maps and the old rows)",
    "migrations/event_migration/": "R5 (reads the old tables and attribute names)",
    "tests/migrations/": "R5",
    "tests/fixtures/event_migration/": "R5 (stored rows of the old tables, for the migration tests)",
    "migrations/archive/": "forever (historical one-offs)",
    "docs/": "forever (historical docs)",
    "tests/test_no_booker_term.py": "forever (this guard)",
}
# file -> the one line that may stay: the stored attribute name of the frozen attendance map (C strips the maps)
ALLOWED_LINES = {"core/events.py": re.compile(r'^RETIRED_ATTRIBUTES = \("participants", "bookers", "lineup"\)$')}


def leftovers() -> list[str]:
    files = subprocess.run(["git", "ls-files"], cwd=API, capture_output=True, text=True, check=True).stdout.split()
    hits = []
    for name in files:
        if name.startswith(tuple(ALLOWED)):
            continue
        path = API / name
        if not path.is_file() or path.suffix in (".png", ".jpg", ".gz", ".ico", ".pdf"):
            continue
        if DETECT.search(name):
            hits.append(f"{name} (file name)")
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if DETECT.search(line) and not STOP.search(line):
                allowed_line = ALLOWED_LINES.get(name)
                if allowed_line and allowed_line.search(line):
                    continue
                hits.append(f"{name}:{number}: {line.strip()[:120]}")
    return hits


def test_the_term_booker_is_gone_outside_the_allowlist():
    hits = leftovers()
    assert not hits, f"{len(hits)} leftovers:\n" + "\n".join(hits)


def test_the_detection_catches_every_spelling():
    for text in ("bookers", "Booker", "patch_booker", "BOOKERS", "label_manual_bookers_title"):
        assert DETECT.search(text), text
    for text in ("book", "booking", "participation"):
        assert not DETECT.search(text), text
    assert STOP.search("tests/test_no_booker_term.py") and not STOP.search("bookers")
