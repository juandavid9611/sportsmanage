"""Guard of the retired term "tour" (remove-tour-term, section 4 and docs/NAMING.md): no tracked API file says it
(identifiers, comments, strings, HTTP details) outside the allowlist below. `tournament`, `walktour`, the `photoUrl`
false positive and the guided-tour onboarding family (D9) are not the term."""
import pathlib
import re
import subprocess

API = pathlib.Path(__file__).resolve().parent.parent
DETECT = re.compile(r"(?i)(?<!walk)(?<!pho)tour(?!nament)")
# The guided-tour onboarding feature (walktour, D9) and references to this guard by its file name are not the term.
STOP = re.compile(r"[Tt]our_?[Pp]references|tour-preferences|tourPrefs|[Ss]een(Invoice)?Tour|mark_tour_seen|tour_key"
                  r"|tourKey|tour_invoice_|tour-seen|[Tt]ourHelpers|handleTourCallback|test_no_tour_term\.py")
# path prefix -> until when it may still say the term
ALLOWED = {
    "api/legacy_routes.py": "R4 (the legacy /tours routes)",
    "core/legacy_wire.py": "R4 (the old wire shapes)",
    "tests/test_legacy_routes.py": "R4",
    "tests/test_legacy_wire.py": "R4",
    "tests/finance/test_legacy_routes_auth.py": "R4",
    "tests/finance/legacy_wire_capture.py": "R4 (golden capture helpers)",
    "tests/fixtures/legacy_wire/": "R4 (golden fixtures of the old routes)",
    "migrations/event_migration/": "R5 (reads the old tables and attribute names)",
    "tests/migrations/": "R5",
    "migrations/archive/": "R5 (historical one-offs)",
    "docs/": "forever (historical docs, D10)",
    "tests/test_no_tour_term.py": "forever (this guard)",
    "tests/test_no_old_tables.py": "R5 (names the old env vars)",
}
# file -> lines that may stay (the moto fixture mirrors the infra stack until R5)
ALLOWED_LINES = {"tests/finance/conftest.py": re.compile(r'"Tour": \("TOUR_TABLE_NAME"')}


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


def test_the_term_tour_is_gone_outside_the_allowlist():
    hits = leftovers()
    assert not hits, f"{len(hits)} leftovers:\n" + "\n".join(hits)


def test_the_detection_skips_the_false_friends():
    for text in ("tournament_id", "walktour", "photoUrl", "TOURNAMENT"):
        assert not DETECT.search(text), text
    for text in ("tour_id", "TourService", "/tours", "TOUR_TABLE_NAME", "detour"):
        assert DETECT.search(text), text
    assert STOP.search("tour_preferences") and STOP.search("markTourSeen".replace("mark", "Seen"))
