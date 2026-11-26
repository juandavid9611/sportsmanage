#!/usr/bin/env python3
"""HTTP verification of the event migration (remove-tour-term, M-prod steps 2, 9 and 11).

  --snapshot before.json   read what the screens read and save it (read-only): the club competitions, the
                           public overview, the votation preview, the insights, the users analytics, and with
                           --events also GET /events (every page) and 20 sampled GET /events/{id}.
                           R4 removed the legacy routes (/calendar, /tours, /club-tournaments/{id}/matches*), so
                           their reads are no longer taken; a before.json saved earlier with them still compares:
                           a read missing on one side is skipped (see compare).
  --compare before.json    take the same reads again and compare them, ignoring the documented differences
                           (D11 dates as instants, D12 titles of the dry run's divergent_title ids given with
                           --divergent-titles, D13 image key paths, createdAt, createTour; D14 generated training
                           titles and a typed title moved to a blank description; D15 money seen as other and a
                           friendly as a match). A non-200 /events read
                           is a failure.
                           Prints the differing keys and paths only, never values. Exit 0 only when equal.
  --write-checks           in --workspace (a TEST workspace): create an event, RSVP yes and no, patch a booker stat,
                           set a score, save a one-entry lineup on a test match of a test competition; read every
                           change back through /events (the legacy routes are gone since R4); delete everything
                           it created.

The admin id token comes from env SM_ID_TOKEN and is never printed or logged.

Usage:
    SM_ID_TOKEN=... python -m migrations.event_migration.verify_event_migration --base-url https://api... \
        --account <account id> --workspaces ws1,ws2 --snapshot before.json
    ... --compare before.json [--events]
    ... --write-checks --workspace <test workspace>
"""
import argparse
import base64
import json
import os
import random
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from core.events import to_utc_iso, training_title  # noqa: E402

SAMPLED_EVENTS = 20
DATE_KEYS = ("start", "end", "startDate", "endDate", "start_at", "end_at")
IGNORED_KEYS = ("createdAt", "createTour", "generatedAt", "created_at", "updated_at")


class Api:
    """Minimal HTTP client; `session` is anything with requests' `request(method, url, params=, json=, headers=)`."""

    def __init__(self, base_url: str, account_id: str, token: str, session=None) -> None:
        if session is None:
            import requests
            session = requests.Session()
        self._session, self._base = session, base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {token}", "X-Account-Id": account_id}
        self.account_id = account_id

    def call(self, method: str, path: str, params: dict | None = None, body: Any = None) -> tuple[int, Any]:
        res = self._session.request(method, self._base + path, params=params, json=body, headers=self._headers)
        try:
            payload = res.json()
        except ValueError:
            payload = None
        return res.status_code, payload


def token_expired(token: str, now: float | None = None) -> bool:
    """True when the JWT's `exp` claim is in the past or unreadable (claims read without verification; never printed)."""
    try:
        payload = token.split(".")[1]
        exp = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))).get("exp")
        return not isinstance(exp, (int, float)) or exp <= (time.time() if now is None else now)
    except (IndexError, ValueError):
        return True


def token_subject(token: str) -> str | None:
    """The `sub` claim of a JWT, read without verification (the API verifies it); never printed."""
    try:
        payload = token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))).get("sub")
    except (IndexError, ValueError):
        return None


# ── snapshot and compare ──

def _all_events(api: Api, workspace: str) -> tuple[int, list[dict]]:
    """(status, every item); a non-200 page stops the read and is a failure."""
    items, cursor = [], None
    while True:
        params = {"workspace_id": workspace, "limit": 200, **({"cursor": cursor} if cursor else {})}
        status, body = api.call("GET", "/events", params)
        if status != 200:
            return status, items
        items += body.get("items", [])
        cursor = body.get("next_cursor")
        if not cursor:
            return 200, items


def snapshot(api: Api, workspaces: list[str], *, month: str, events: bool = False, seed: int = 7) -> dict:
    reads: dict[str, Any] = {}

    def read(key, path, params=None):
        status, body = api.call("GET", path, params)
        reads[key] = {"status": status, "body": body}
        return body

    read("public_overview", f"/public/clubs/{api.account_id}/overview")
    for ws in workspaces:
        p = {"workspace_id": ws}
        competitions = read(f"competitions:{ws}", "/club-tournaments", p)
        if reads[f"competitions:{ws}"]["status"] != 200 or not isinstance(competitions, list):
            competitions = []  # a failed list is reported by failed_reads; never iterate an error body
        read(f"votation_preview:{ws}", "/votations/preview", {**p, "month": month, "min_pct": 0})
        for pillar in ("competitive", "training"):
            read(f"insights:{ws}:{pillar}", f"/insights/{pillar}", p)
        for path in ("/assists_stats", "/top_goals_and_assists", "/workspace_assists_stats", "/wins_draws_loses"):
            read(f"analytics:{ws}:{path}", path, p)
        if events:
            status, items = _all_events(api, ws)
            reads[f"events:{ws}"] = {"status": status, "body": items}
            for item in random.Random(seed).sample(items, min(SAMPLED_EVENTS, len(items))):
                read(f"event:{item['id']}", f"/events/{item['id']}")
    return reads


_IMAGE_PATH = re.compile(r"(/accounts/[^/]+/)tours/")


def failed_reads(reads: dict) -> list[str]:
    """The /events reads that did not answer 200 (they are failures, not differences)."""
    return sorted(k for k, v in reads.items() if k.startswith(("events:", "event:")) and v.get("status") != 200)


def non_ok_reads(reads: dict) -> list[str]:
    """Every read that did not answer 200 (information for the operator; the public overview may 404)."""
    return sorted(k for k, v in reads.items() if v.get("status") != 200)


# D15: the old bundle sees money as other and a friendly as a match (applied to both sides).
_CATEGORY_SEEN = {"money": "other", "friendly": "match"}
_GENERATED = "<generated training title>"


def _blank(value: Any) -> bool:
    return not (isinstance(value, str) and value.strip())


def align_decisions(before: Any, after: Any) -> None:
    """D14, pair by pair (normalized bodies, items paired by id): the title of a training on the calendar and the
    details name of a training are accepted when the AFTER side is exactly the generated title for its start; a
    description that was blank before and now holds the typed calendar title (description_from_title) is accepted.
    Everything else stays strict. Changes the bodies in place."""
    if isinstance(before, list) and isinstance(after, list):
        if all(isinstance(v, dict) and "id" in v for v in before + after):
            by_id = {v["id"]: v for v in before}
            for item in after:
                if item["id"] in by_id:
                    align_decisions(by_id[item["id"]], item)
        return
    if not (isinstance(before, dict) and isinstance(after, dict)):
        return
    if after.get("category") == "training" and "tourId" in after and "title" in after:  # a /calendar item
        if after["title"] == training_title(after.get("start")):
            if _blank(before.get("description")) and after.get("description") == before.get("title"):
                after["description"] = before.get("description")
            before["title"] = after["title"] = _GENERATED
    if after.get("eventType") == "training" and "name" in after:  # a /tours item
        if after["name"] == training_title((after.get("available") or {}).get("startDate")):
            before["name"] = after["name"] = _GENERATED
    for key in before.keys() & after.keys():
        if isinstance(before[key], (list, dict)):
            align_decisions(before[key], after[key])


def normalize(value: Any, divergent_titles: frozenset = frozenset()) -> Any:
    """The documented differences, applied the same way to both sides. D12 masks the title only for the calendar
    ids the dry run listed as divergent_title; D13 rewrites the image path segment only."""
    if isinstance(value, list):
        out = [normalize(v, divergent_titles) for v in value]
        if all(isinstance(v, dict) and "id" in v for v in out):
            out.sort(key=lambda v: str(v["id"]))
        return out
    if isinstance(value, str):
        return _IMAGE_PATH.sub(r"\1events/", value)                          # D13
    if not isinstance(value, dict):
        return value
    out = {}
    for key, v in value.items():
        if key in IGNORED_KEYS:
            continue
        if key in DATE_KEYS and v is not None:
            out[key] = to_utc_iso(v) or v                                     # D11
        elif key == "available" and isinstance(v, dict):
            out[key] = {k: to_utc_iso(x) if x is not None else None for k, x in v.items()}
        elif key in ("category", "eventType") and isinstance(v, str):
            out[key] = _CATEGORY_SEEN.get(v, v)                                # D15
        else:
            out[key] = normalize(v, divergent_titles)
    if "name" in out and out.get("calendarEventId") in divergent_titles:        # D12
        out["name"] = "<divergent title>"
    return out


def diff_paths(before: Any, after: Any, path: str = "") -> list[str]:
    if isinstance(before, dict) and isinstance(after, dict):
        out = []
        for key in sorted(before.keys() | after.keys(), key=str):
            if key not in before or key not in after:
                out.append(f"{path}/{key} (only in {'after' if key in after else 'before'})")
            else:
                out += diff_paths(before[key], after[key], f"{path}/{key}")
        return out
    if isinstance(before, list) and isinstance(after, list):
        if len(before) != len(after):
            return [f"{path} (length {len(before)} != {len(after)})"]
        return [p for i, (b, a) in enumerate(zip(before, after)) for p in diff_paths(b, a, f"{path}[{i}]")]
    return [] if before == after else [path or "/"]


def compare(before: dict, after: dict, divergent_titles: set | frozenset = frozenset()) -> list[str]:
    problems = []
    for key in sorted(before):
        if key not in after:
            continue  # e.g. /events reads only taken after R2, legacy reads no longer taken after R4
        b, a = before[key], after[key]
        if b["status"] != a["status"]:
            problems.append(f"{key}: status {b['status']} != {a['status']}")
            continue
        titles = frozenset(divergent_titles)
        b_body, a_body = normalize(b["body"], titles), normalize(a["body"], titles)
        align_decisions(b_body, a_body)
        problems += [f"{key}: {p}" for p in diff_paths(b_body, a_body)]
    return problems


# ── write checks ──

def _person(view: dict | None, person_id: str) -> dict | None:
    """The participation of one person in an event view (None when absent)."""
    return next((p for p in (view or {}).get("participations") or [] if p.get("person_id") == person_id), None)


def write_checks(api: Api, workspace: str, user_id: str, *, insights: bool = True) -> list[str]:
    """Exercise every write path on a test workspace; returns the failed checks (empty = all passed)."""
    failures: list[str] = []
    created_events: list[str] = []
    competition = None
    w = {"workspace_id": workspace}

    def check(name, ok):
        print(f"  {'ok  ' if ok else 'FAIL'} {name}")
        if not ok:
            failures.append(name)

    start = (datetime.now(timezone.utc) + timedelta(days=1)).replace(microsecond=0).isoformat()
    try:
        status, event = api.call("POST", "/events", w, {"title": "verify-event-migration", "category": "training",
                                                        "start_at": start})
        check("create event", status == 200)
        if status != 200:
            return failures
        event_id = event["id"]
        created_events.append(event_id)
        status, after = api.call("POST", f"/events/{event_id}/participate", w, {"value": True})
        check("rsvp yes", status == 200 and (_person(after, user_id) or {}).get("rsvp") == "yes")
        _, listed = api.call("GET", "/events", {**w, "since": start})
        check("/events lists it", any(i.get("id") == event_id for i in (listed or {}).get("items") or []))
        status, _ = api.call("PATCH", f"/events/{event_id}/participations/{user_id}", w, {"goals": 1})
        _, read_back = api.call("GET", f"/events/{event_id}")
        check("participation stat", status == 200 and (_person(read_back, user_id) or {}).get("goals") == 1)
        status, _ = api.call("PUT", f"/events/{event_id}", w, {"scores": {"home": 2, "away": 1}})
        _, read_back = api.call("GET", f"/events/{event_id}")
        check("score", status == 200 and (read_back or {}).get("scores") == {"home": 2, "away": 1})
        status, after = api.call("POST", f"/events/{event_id}/participate", w, {"value": False})
        kept = _person(after, user_id) or {}
        check("rsvp no keeps the attendance record with a stat",
              status == 200 and kept.get("rsvp") == "no" and kept.get("attended") is not None)
        if insights:
            status, _ = api.call("GET", "/insights/training", w)
            check("insights answer", status == 200)

        status, competition = api.call("POST", "/club-tournaments", w, {"name": "verify-event-migration"})
        check("create test competition", status == 200)
        competition = competition if status == 200 else None
        if competition:
            status, entry = api.call("POST", f"/club-tournaments/{competition['id']}/roster", w, {"userId": user_id})
            check("roster entry", status == 200)
            status, match = api.call("POST", "/events", w, {"title": "verify-match", "category": "match",
                                                            "start_at": start, "competition_id": competition["id"]})
            check("create match event", status == 200)
            if status == 200:
                created_events.append(match["id"])
                status, saved = api.call("PUT", f"/events/{match['id']}/lineup", w,
                                         {"entries": [{"rosterEntryId": entry["id"], "calledUp": True}]})
                check("lineup", status == 200 and bool((saved or {}).get("lineup_saved_at"))
                      and [p.get("roster_entry_id") for p in saved.get("participations") or [] if p.get("called_up")]
                      == [entry["id"]])
                _, matches = api.call("GET", "/events", {**w, "competition_id": competition["id"]})
                check("the competition's matches show the lineup",
                      any(m.get("id") == match["id"] and m.get("lineup_saved_at")
                          and any(p.get("called_up") for p in m.get("participations") or [])
                          for m in (matches or {}).get("items") or []))
    finally:
        for event_id in created_events:
            status, _ = api.call("DELETE", f"/events/{event_id}", w)
            check(f"cleanup event {event_id}", status == 200)
        if competition:
            status, _ = api.call("DELETE", f"/club-tournaments/{competition['id']}", w)
            check("cleanup competition", status == 200)
    return failures


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify the event migration over HTTP")
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--account", required=True)
    parser.add_argument("--workspaces", default="")
    parser.add_argument("--month", default=datetime.now(timezone.utc).strftime("%Y-%m"))
    parser.add_argument("--events", action="store_true", help="also read GET /events (after R2)")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--snapshot")
    group.add_argument("--compare")
    group.add_argument("--write-checks", action="store_true")
    parser.add_argument("--workspace", help="the TEST workspace of --write-checks")
    parser.add_argument("--divergent-titles", default="",
                        help="comma-separated calendar ids of the dry run's divergent_title list (D12)")
    args = parser.parse_args()
    token = (os.environ.get("SM_ID_TOKEN") or "").strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    if not token:
        print("ABORT: set SM_ID_TOKEN (an admin id token).")
        sys.exit(2)
    if token_expired(token):
        print("ABORT: the id token is expired (or has no exp). Log out and in again and copy a fresh .idToken.")
        sys.exit(2)
    api = Api(args.base_url, args.account, token)
    workspaces = [w for w in args.workspaces.split(",") if w]
    if args.write_checks:
        if not args.workspace:
            print("ABORT: --write-checks needs --workspace (a test workspace).")
            sys.exit(2)
        sys.exit(1 if write_checks(api, args.workspace, token_subject(token)) else 0)
    reads = snapshot(api, workspaces, month=args.month, events=args.events)
    failed = failed_reads(reads)
    for key in failed:
        print(f"  FAIL {key}: status {reads[key]['status']}")
    counts: dict[int, int] = {}
    for v in reads.values():
        counts[v["status"]] = counts.get(v["status"], 0) + 1
    print("read statuses:", ", ".join(f"{k}: {n}" for k, n in sorted(counts.items())))
    for key in non_ok_reads(reads):
        print(f"  NOT 200 {key}: status {reads[key]['status']}")
    if args.snapshot:
        with open(args.snapshot, "w", encoding="utf-8") as fh:
            json.dump(reads, fh)
        print(f"snapshot of {len(reads)} reads written to {args.snapshot} (PII: keep it outside the repo)")
        sys.exit(1 if failed else 0)
    with open(args.compare, encoding="utf-8") as fh:
        problems = compare(json.load(fh), reads, {i for i in args.divergent_titles.split(",") if i})
    for problem in problems:
        print(f"  DIFF {problem}")
    print("No differences." if not problems else f"{len(problems)} differences.")
    sys.exit(1 if problems or failed else 0)


if __name__ == "__main__":
    main()
