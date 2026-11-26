"""Guard of the retired event-model switches and old table env vars (remove-tour-term R5, participation fold-in C): no
API code (outside tests/ and docs/) reads them and the infra stack does not set them. Replaces test_no_old_tables.py,
deleted with the old tables."""
import pathlib
import re
import subprocess

API = pathlib.Path(__file__).resolve().parent.parent
STACK = API.parent / "infra" / "sportsmanage_infra" / "sportsmanage_infra_stack.py"
RETIRED = ("EVENTS_API", "EVENTS_API_SHADOW", "EVENT_READS", "LINEUP_MIRROR", "TOUR_TABLE_NAME",
           "CALENDAR_TABLE_NAME", "CLUB_MATCH_TABLE_NAME", "EVENT_TABLE_NAME")
# Whole names only: CLUB_EVENT_TABLE_NAME is live and is not EVENT_TABLE_NAME.
DETECT = re.compile(r"(?<![A-Z0-9_])(" + "|".join(RETIRED) + r")(?![A-Z0-9_])")
SKIP = ("tests/", "docs/")


def _hits(name: str, text: str) -> list[str]:
    return [f"{name}:{n}: {line.strip()[:120]}" for n, line in enumerate(text.splitlines(), 1) if DETECT.search(line)]


def test_no_api_code_reads_a_retired_switch():
    files = subprocess.run(["git", "ls-files"], cwd=API, capture_output=True, text=True, check=True).stdout.split()
    hits = []
    for name in files:
        path = API / name
        if name.startswith(SKIP) or path.suffix not in (".py", ".sh", ".toml", ".cfg", ".ini", ".env", ".example"):
            continue
        if path.is_file():
            hits += _hits(name, path.read_text(encoding="utf-8", errors="ignore"))
    assert not hits, "\n".join(hits)


def test_the_stack_does_not_set_a_retired_switch():
    assert STACK.is_file(), STACK
    hits = _hits("infra stack", STACK.read_text(encoding="utf-8"))
    assert not hits, "\n".join(hits)


def test_the_detection_matches_whole_names_only():
    for text in RETIRED:
        assert DETECT.search(f'os.getenv("{text}")'), text
    for text in ("CLUB_EVENT_TABLE_NAME", "TOURNAMENT_MATCH_EVENT_TABLE_NAME", "EVENT_WRITES", "EVENT_MATCH_GSI"):
        assert not DETECT.search(text), text
