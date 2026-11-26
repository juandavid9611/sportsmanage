#!/usr/bin/env python3
"""HTTP verification of the participation fold (plan participation-fold-in, P1.7; M-P steps 2, 9 and 11).

  --snapshot before.json   read what the screens read and save it (read-only): GET /events of every workspace
                           (every page, WITHOUT include, so after P1 the old-wire maps rendered from the rows are
                           what is compared), 20 sampled GET /events/{id} and their GET /events/{id}/participations,
                           the votation preview of the current and the previous month, the users analytics, the
                           public overview and the insights. Take it with the PRE-P1 code live (step 2).
  --compare before.json    take the same reads again and compare. Normalized on both sides: lineup entries ordered
                           by roster entry id with the six stats; a missing attendance-entry key reads as its default;
                           `avatarUrl` and `guests` of an old attendance entry are not compared (the web
                           re-derives avatars and never reads guests; `id` is compared, the attendance grid keys
                           its players by it); the keys P1 adds to an event view (`participations`,
                           `participation_summary`, `lineup_saved_at`) are not compared. With --plan <plan.json> (the
                           frozen dry run of step 5) the ONLY other differences ignored are the ones the dry run
                           listed: the D8 decisions (one copy of each stat: the decided side), the `name_mismatch`
                           sign-up names, the `attendance_id_mismatch` entry ids, the
                           `orphan_lineup_entry` and `non_dict_booker` entries the fold drops.
                           Every sampled event's GET /events/{id}/participations must agree with its old-wire maps.
                           --accept-public-overview-change accepts a different public overview (P1 fixes its event
                           projection, commit 7ce26ae: the overview was empty before).
                           Prints the differing keys and paths only, never values. Exit 0 only when equal.
  --write-checks           only with --env dev (prod needs --i-have-owner-ok), in --workspace (a TEST workspace):
                           creates its own test event, competition and match; RSVP yes (row rsvp yes, attended),
                           patch goals 2, RSVP no (row kept, rsvp no); the rostered user's sign-up to the match
                           calls him up (D4); a guest lineup save and a guest stat patch; a save without the guest
                           deletes the guest row; then deletes everything and checks nothing is left.

Since P2 the API no longer renders the old-wire maps: --snapshot/--compare compare those maps, so they only make
sense while a pre-P1 or P1 API is live (a rollback redeploys the pre-P1 code). --compare refuses (exit 2, nothing
compared) when the snapshot or the live reads hold an event view with `participations` but none of the old maps
(the P2 wire). --write-checks uses the new routes only and works on P1 and P2.

The admin id token comes from env SM_ID_TOKEN (a leading "Bearer " is stripped); it is never printed or logged, and
an expired token is refused. It prints which reads did not answer 200 and the status counts, never values.

Usage:
    SM_ID_TOKEN=... python -m migrations.participation_fold.verify_fold --base-url https://api... \
        --account <account id> --workspaces ws1,ws2 --snapshot before.json
    ... --compare before.json --plan <dir2>/plan.json
    ... --write-checks --env dev --workspace <test workspace>
"""
import argparse
import base64
import copy
import json
import os
import random
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

SAMPLED_EVENTS = 20
ADDED_BY_P1 = ("participations", "participation_summary", "lineup_saved_at")
# Not compared: the web re-derives avatars from live users and never reads `guests`. `id` IS compared: the
# attendance grid (web attendance-view.jsx) keys its players by it.
ENTRY_CONSTANTS = ("avatarUrl", "guests")
_ENTRY_DEFAULTS = {"approved": False, "late": False, "yellowCard": False, "redCard": False, "mvp": False,
                   "goals": 0, "assists": 0, "name": ""}
_STATS = ("goals", "assists", "mvp", "late", "yellow_card", "red_card")
_STAT_DEFAULTS = {"goals": 0, "assists": 0, "mvp": False, "late": False, "yellow_card": False, "red_card": False}
_ENTRY_KEY = {"goals": "goals", "assists": "assists", "mvp": "mvp", "late": "late", "yellow_card": "yellowCard",
              "red_card": "redCard"}
META = "_meta"  # {"month": ...} of a saved snapshot; not a read
ANALYTICS = ("/assists_stats", "/top_goals_and_assists", "/workspace_assists_stats", "/wins_draws_loses")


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


def _claims(token: str) -> dict:
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


def token_expired(token: str, now: float | None = None) -> bool:
    """True when the JWT's `exp` is in the past or unreadable (claims read without verification; never printed)."""
    try:
        exp = _claims(token).get("exp")
    except (IndexError, ValueError, AttributeError):
        return True
    return not isinstance(exp, (int, float)) or exp <= (time.time() if now is None else now)


def token_subject(token: str) -> str | None:
    try:
        return _claims(token).get("sub")
    except (IndexError, ValueError, AttributeError):
        return None


def clean_token(raw: str | None) -> str:
    token = (raw or "").strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    return token


# ── snapshot ──

def _months(month: str) -> list[str]:
    first = datetime.strptime(month + "-01", "%Y-%m-%d")
    previous = (first - timedelta(days=1)).strftime("%Y-%m")
    return [month, previous]


def _all_events(api: Api, workspace: str) -> tuple[int, list[dict]]:
    """(status, every item) WITHOUT include; a non-200 page stops the read and is a failure."""
    items, cursor = [], None
    while True:
        params = {"workspace_id": workspace, "limit": 200, **({"cursor": cursor} if cursor else {})}
        status, body = api.call("GET", "/events", params)
        if status != 200 or not isinstance(body, dict):
            return status, items
        items += body.get("items", [])
        cursor = body.get("next_cursor")
        if not cursor:
            return 200, items


def snapshot(api: Api, workspaces: list[str], *, month: str, seed: int = 7) -> dict:
    reads: dict[str, Any] = {}

    def read(key, path, params=None):
        status, body = api.call("GET", path, params)
        reads[key] = {"status": status, "body": body}

    read("public_overview", f"/public/clubs/{api.account_id}/overview")
    for ws in workspaces:
        p = {"workspace_id": ws}
        for m in _months(month):
            read(f"votation_preview:{ws}:{m}", "/votations/preview", {**p, "month": m, "min_pct": 0})
        for pillar in ("competitive", "training"):
            read(f"insights:{ws}:{pillar}", f"/insights/{pillar}", p)
        for path in ANALYTICS:
            read(f"analytics:{ws}:{path}", path, p)
        status, items = _all_events(api, ws)
        reads[f"events:{ws}"] = {"status": status, "body": items}
        ordered = sorted(items, key=lambda i: str(i.get("id")))
        for item in random.Random(seed).sample(ordered, min(SAMPLED_EVENTS, len(ordered))):
            read(f"event:{item['id']}", f"/events/{item['id']}")
            read(f"participations:{item['id']}", f"/events/{item['id']}/participations", p)
    return reads


def failed_reads(reads: dict) -> list[str]:
    """The reads that did not answer 200 and are failures: every read except the public overview (it may 404) and
    the participations route (it answers 404 on the pre-P1 code)."""
    return sorted(k for k, v in reads.items() if v.get("status") != 200
                  and k != "public_overview" and not k.startswith("participations:"))


def non_ok_reads(reads: dict) -> list[str]:
    return sorted(k for k, v in reads.items() if v.get("status") != 200)


def status_counts(reads: dict) -> dict[int, int]:
    counts: dict[int, int] = {}
    for v in reads.values():
        counts[v.get("status")] = counts.get(v.get("status"), 0) + 1
    return counts


# ── the dry run's lists (plan.json of the frozen dry run) ──

class DryRun:
    """What the frozen dry run listed: who each roster entry of an event is, the decisions, and the ids whose
    difference is documented."""

    def __init__(self, plan: dict | None = None) -> None:
        plan = plan or {}
        self.person = {(t["event_id"], t["roster_entry_id"]): t["user_id"] for t in plan.get("targets", [])
                       if t.get("roster_entry_id")}
        self.guests = {t["id"] for t in plan.get("targets", []) if t.get("guest")}
        self.decisions = plan.get("decisions") or {}
        notes = plan.get("notes") or {}
        self.name_mismatch = set(notes.get("name_mismatch", []))
        self.id_mismatch = set(notes.get("attendance_id_mismatch", []))
        self.non_dict = set(notes.get("non_dict_booker", []))
        self.orphan_entries = set(notes.get("orphan_lineup_entry", []))
        self.given = bool(plan)

    def side(self, event_id: str, person: str, stat: str) -> str:
        decision = self.decisions.get(f"{event_id}#{person}")
        if isinstance(decision, dict):
            return decision.get(stat, "booker")
        return decision or "booker"


def _normal_entry(entry: Any) -> Any:
    if not isinstance(entry, dict):
        return entry
    out = {**_ENTRY_DEFAULTS, **{k: v for k, v in entry.items() if k not in ENTRY_CONSTANTS}}
    out["name"] = out["name"] or ""
    return out


def normalize_event(view: Any, dry: DryRun, before: bool) -> Any:
    """One event view with the documented differences applied (the dry-run ones on the BEFORE side only)."""
    if not isinstance(view, dict):
        return view
    view = {k: v for k, v in copy.deepcopy(view).items() if k not in ADDED_BY_P1}
    event_id = view.get("id")
    participants = view.get("participants")
    bookers = view.get("bookers")
    if isinstance(bookers, dict):
        if before:
            bookers = {u: e for u, e in bookers.items() if f"{event_id}#{u}" not in dry.non_dict}
        bookers = {u: _normal_entry(e) for u, e in bookers.items()}
        for u, e in bookers.items():  # the dry run listed an entry whose id is not its user id: compat renders the id
            if f"{event_id}#{u}" in dry.id_mismatch and isinstance(e, dict):
                e.pop("id", None)
        view["bookers"] = bookers
    if isinstance(participants, dict):
        view["participants"] = {u: ("<name>" if f"{event_id}#{u}" in dry.name_mismatch else (n or ""))
                                for u, n in participants.items()}
    lineup = view.get("lineup")
    if isinstance(lineup, dict) and isinstance(lineup.get("entries"), list):
        entries = []
        for index, entry in enumerate(lineup["entries"]):
            if not isinstance(entry, dict):
                continue
            rid = entry.get("roster_entry_id")
            if before and (f"{event_id}#{rid}" in dry.orphan_entries or
                           (not rid and f"{event_id}#entry{index}" in dry.orphan_entries)):
                continue
            entry = {**_STAT_DEFAULTS, **entry}
            person = dry.person.get((event_id, rid))
            if before and person and isinstance(bookers, dict) and isinstance(bookers.get(person), dict):
                for stat in _STATS:  # D8: one copy; the decided side on both
                    if dry.side(event_id, person, stat) == "lineup":
                        bookers[person][_ENTRY_KEY[stat]] = entry[stat]
                    else:
                        entry[stat] = bookers[person][_ENTRY_KEY[stat]]
            entries.append(entry)
        view["lineup"] = {**lineup, "entries": sorted(entries, key=lambda e: str(e.get("roster_entry_id")))}
    return view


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


def _events_body(body: Any, dry: DryRun, before: bool) -> Any:
    if isinstance(body, list):
        return sorted((normalize_event(v, dry, before) for v in body), key=lambda v: str((v or {}).get("id")))
    return normalize_event(body, dry, before)


def agreement(reads: dict) -> list[str]:
    """Each sampled event's participations (200) against its old-wire maps: the same people (ids only)."""
    problems = []
    for key, value in sorted(reads.items()):
        if not key.startswith("participations:") or value.get("status") != 200:
            continue
        event_id = key.split(":", 1)[1]
        view = (reads.get(f"event:{event_id}") or {}).get("body") or {}
        items = (value.get("body") or {}).get("items") or []
        users = [i for i in items if not i.get("guest")]
        checks = {
            "participants": ({i["person_id"] for i in users if i.get("rsvp") == "yes"},
                             set((view.get("participants") or {}).keys())),
            "bookers": ({i["person_id"] for i in users if i.get("attended") is not None},
                        set((view.get("bookers") or {}).keys())),
        }
        if isinstance(view.get("lineup"), dict):
            checks["lineup"] = ({i["roster_entry_id"] for i in items if i.get("roster_entry_id")},
                                {e.get("roster_entry_id") for e in view["lineup"].get("entries") or []})
        problems += [f"{key}: {name} disagrees with GET /events/{event_id}" for name, (rows, maps) in checks.items()
                     if rows != maps]
    return problems


_OLD_MAPS = ("participants", "bookers")


def new_wire_reads(reads: dict) -> list[str]:
    """The event reads that answered the P2 wire: a view with `participations` and none of the old maps (there is
    nothing to compare: the maps are what --compare checks)."""
    out = []
    for key, value in sorted((reads or {}).items()):
        if not key.startswith(("events:", "event:")) or not isinstance(value, dict):
            continue
        body = value.get("body")
        views = body if isinstance(body, list) else [body]
        if any(isinstance(v, dict) and "participations" in v and not any(m in v for m in _OLD_MAPS) for v in views):
            out.append(key)
    return out


def compare(before: dict, after: dict, dry: DryRun | None = None, *,
            accept_public_overview: bool = False) -> list[str]:
    dry = dry or DryRun()
    problems = []
    for key in sorted((before.keys() | after.keys()) - {META}):
        if key.startswith("participations:"):
            continue  # the participations route exists from P1 on; checked by `agreement`
        if key not in after or key not in before:
            # other --workspaces, a month that changed (UTC) or a sampled event that is gone: never "equal"
            problems.append(f"{key}: read only {'before' if key in before else 'after'}")
            continue
        if key == "public_overview" and accept_public_overview:
            continue
        b, a = before[key], after[key]
        if b["status"] != a["status"]:
            problems.append(f"{key}: status {b['status']} != {a['status']}")
            continue
        if key.startswith(("events:", "event:")):
            b_body, a_body = _events_body(b["body"], dry, True), _events_body(a["body"], dry, False)
        else:
            b_body, a_body = b["body"], a["body"]
        problems += [f"{key}: {p}" for p in diff_paths(b_body, a_body)]
    return problems + agreement(after)


# ── write checks ──

def _rows(api: Api, event_id: str, workspace: str) -> tuple[int, dict[str, dict]]:
    status, body = api.call("GET", f"/events/{event_id}/participations", {"workspace_id": workspace})
    items = (body or {}).get("items") or [] if status == 200 else []
    return status, {i["person_id"]: i for i in items}


def write_checks(api: Api, workspace: str, user_id: str) -> list[str]:
    """Exercise every per-person write on a test workspace; returns the failed checks (empty = all passed)."""
    failures: list[str] = []
    created: list[str] = []
    competition = None
    w = {"workspace_id": workspace}

    def check(name, ok):
        print(f"  {'ok  ' if ok else 'FAIL'} {name}")
        if not ok:
            failures.append(name)

    start = (datetime.now(timezone.utc) + timedelta(days=1)).replace(microsecond=0).isoformat()
    try:
        status, event = api.call("POST", "/events", w, {"title": "verify-fold", "category": "training",
                                                        "start_at": start})
        check("create event", status == 200)
        if status != 200:
            return failures
        event_id = event["id"]
        created.append(event_id)
        status, _ = api.call("POST", f"/events/{event_id}/participate", w, {"value": True})
        _, rows = _rows(api, event_id, workspace)
        mine = rows.get(user_id) or {}
        check("rsvp yes: row rsvp yes, attended", status == 200 and mine.get("rsvp") == "yes"
              and mine.get("attended") is True)
        status, row = api.call("PATCH", f"/events/{event_id}/participations/{quote(user_id, safe='')}", w,
                               {"goals": 2})
        check("patch goals", status == 200 and (row or {}).get("goals") == 2)
        status, _ = api.call("POST", f"/events/{event_id}/participate", w, {"value": False})
        _, rows = _rows(api, event_id, workspace)
        mine = rows.get(user_id) or {}
        check("rsvp no keeps the row with its stat", status == 200 and mine.get("rsvp") == "no"
              and mine.get("goals") == 2)

        status, competition = api.call("POST", "/club-tournaments", w, {"name": "verify-fold"})
        check("create test competition", status == 200)
        competition = competition if status == 200 else None
        if competition:
            cid = competition["id"]
            status, entry = api.call("POST", f"/club-tournaments/{cid}/roster", w, {"userId": user_id})
            check("roster entry (user)", status == 200)
            status, guest = api.call("POST", f"/club-tournaments/{cid}/roster", w, {"guestName": "verify guest"})
            check("roster entry (guest)", status == 200)
            status, match = api.call("POST", "/events", w, {"title": "verify-fold-match", "category": "match",
                                                            "start_at": start, "competition_id": cid})
            check("create match event", status == 200)
            if status == 200 and entry and guest:
                match_id = match["id"]
                created.append(match_id)
                status, _ = api.call("POST", f"/events/{match_id}/participate", w, {"value": True})
                _, rows = _rows(api, match_id, workspace)
                mine = rows.get(user_id) or {}
                check("D4: the rostered user's sign-up calls him up", status == 200 and mine.get("called_up") is True
                      and mine.get("roster_entry_id") == entry["id"])
                body = {"entries": [{"roster_entry_id": entry["id"], "called_up": True, "lineup_status": "starter"},
                                    {"roster_entry_id": guest["id"], "called_up": True, "lineup_status": "sub"}]}
                status, _ = api.call("PUT", f"/events/{match_id}/lineup", w, body)
                guest_person = f"guest#{guest['id']}"
                _, rows = _rows(api, match_id, workspace)
                check("guest lineup save", status == 200 and (rows.get(guest_person) or {}).get("called_up") is True)
                status, row = api.call("PATCH", f"/events/{match_id}/participations/{quote(guest_person, safe='')}",
                                       w, {"goals": 1})
                check("guest stat patch", status == 200 and (row or {}).get("goals") == 1)
                status, _ = api.call("PUT", f"/events/{match_id}/lineup", w, {"entries": body["entries"][:1]})
                _, rows = _rows(api, match_id, workspace)
                check("a save without the guest deletes the guest row", status == 200 and guest_person not in rows)
    finally:
        for event_id in created:
            status, _ = api.call("DELETE", f"/events/{event_id}", w)
            check(f"cleanup event {event_id}", status == 200)
            status, _ = _rows(api, event_id, workspace)
            check(f"no participations left on {event_id}", status == 404)
        if competition:
            status, _ = api.call("DELETE", f"/club-tournaments/{competition['id']}", w)
            check("cleanup competition", status == 200)
    print("Then run reconcile_fold.py: its orphan_row list must not name the events above.")
    return failures


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify the participation fold over HTTP")
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--account", required=True)
    parser.add_argument("--workspaces", default="")
    parser.add_argument("--month", default=datetime.now(timezone.utc).strftime("%Y-%m"),
                        help="YYYY-MM of the votation previews (and the month before); pass the SAME value to the "
                             "snapshot and every compare (the default is the current UTC month)")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--snapshot")
    group.add_argument("--compare")
    group.add_argument("--write-checks", action="store_true")
    parser.add_argument("--plan", help="plan.json of the frozen dry run (the documented differences)")
    parser.add_argument("--accept-public-overview-change", action="store_true")
    parser.add_argument("--env", choices=("dev", "prod"), help="required with --write-checks")
    parser.add_argument("--workspace", help="the TEST workspace of --write-checks")
    parser.add_argument("--i-have-owner-ok", dest="owner_ok", action="store_true")
    args = parser.parse_args()
    token = clean_token(os.environ.get("SM_ID_TOKEN"))
    if not token:
        print("ABORT: set SM_ID_TOKEN (an admin id token).")
        sys.exit(2)
    if token_expired(token):
        print("ABORT: the id token is expired (or has no exp). Log out and in again and copy a fresh .idToken.")
        sys.exit(2)
    api = Api(args.base_url, args.account, token)
    if args.write_checks:
        if not args.workspace or args.env is None:
            print("ABORT: --write-checks needs --env and --workspace (a test workspace).")
            sys.exit(2)
        if args.env == "prod" and not args.owner_ok:
            print("ABORT: write checks on prod need the owner's OK (--i-have-owner-ok).")
            sys.exit(2)
        sys.exit(1 if write_checks(api, args.workspace, token_subject(token)) else 0)
    before = None
    if args.compare:
        with open(args.compare, encoding="utf-8") as fh:
            before = json.load(fh)
        month = (before.get(META) or {}).get("month")
        if month != args.month:
            print(f"ABORT: the snapshot was taken for month {month!r}, this run would read {args.month!r}: pass the "
                  "same --month to every run.")
            sys.exit(2)
        if new_wire_reads(before):
            print("ABORT: the snapshot was taken from a P2 API (event views without the old maps): nothing to compare.")
            sys.exit(2)
    workspaces = [w for w in args.workspaces.split(",") if w]
    reads = snapshot(api, workspaces, month=args.month)
    failed = failed_reads(reads)
    for key in failed:
        print(f"  FAIL {key}: status {reads[key]['status']}")
    print("read statuses:", ", ".join(f"{k}: {n}" for k, n in sorted(status_counts(reads).items(), key=str)))
    for key in non_ok_reads(reads):
        print(f"  NOT 200 {key}: status {reads[key]['status']}")
    if args.snapshot:
        fd = os.open(args.snapshot, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({**reads, META: {"month": args.month}}, fh)
        print(f"snapshot of {len(reads)} reads written to {args.snapshot} (PII: keep it outside the repo)")
        sys.exit(1 if failed else 0)
    if new_wire_reads(reads):
        print("ABORT: the live API serves the P2 wire (event views without the old maps): --compare needs a pre-P1 "
              "or P1 API. Nothing compared.")
        sys.exit(2)
    plan = None
    if args.plan:
        with open(os.path.expanduser(args.plan), encoding="utf-8") as fh:
            plan = json.load(fh)
    else:
        print("WARNING: no --plan: the dry run's documented differences (D8, name_mismatch, orphans) are not ignored.")
    problems = compare(before, reads, DryRun(plan), accept_public_overview=args.accept_public_overview_change)
    for problem in problems:
        print(f"  DIFF {problem}")
    print("No differences." if not problems else f"{len(problems)} differences.")
    sys.exit(1 if problems or failed else 0)

if __name__ == "__main__":
    main()
