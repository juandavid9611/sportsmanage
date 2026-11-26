#!/usr/bin/env python3
"""Fold the per-person event data into one Participation row per (event, person) (plan participation-fold-in,
P0.4 and P1.7). A DRY RUN by default: it never writes a table without --execute.

  1. prints the table names (exit 2 when one is missing, they mix dev and prod, or do not match --env);
  2. point-in-time recovery must be ENABLED on ClubEvent, Participation, ClubRosterEntry, ClubTournament (exit 3);
  3. strongly consistent scans, the fold plan with the default decisions (D8: the attendance value wins);
  4. prints counts, note lists and conflicts: ids, field names and counts only, never names or values;
  5. with --report <dir> (a 0700 folder outside the repo) writes, 0600: conflicts.md (the owner's review, in
     Spanish), decisions.json (a template: "booker" for every conflicting pair) and plan.json (the full plan).
With --decisions <decisions.json> the plan (and its digest) uses the owner's decisions; the pairs without one are
listed. The digest to give to --execute is the one of the frozen dry run WITH the same decisions file.

--execute --decisions <file> --function <API Lambda> --expect-digest <sha> --i-have-owner-ok writes the plan, and
refuses unless: the owner's OK is given (exit 2),
the Lambda has EVENT_WRITES=frozen (exit 4) and serves these ClubEvent and Participation tables (exit 2), every
conflict pair has a decision (exit 5), and the fresh plan's digest equals --expect-digest (exit 1). It writes with
8 threads (one boto3 session each): row updates and creates first, then the event writes (lineup_saved_at), the
deletes last; every write is conditioned on the item as read, so it never overwrites an app write (a failed
condition is listed, exit 1). It prints the counts and a final `done digest=<sha>`. A rerun writes only what is
left: after a complete run the fresh plan is empty (its digest differs: take it from a new dry run).
Exit codes: 0 ok, 1 digest changed or writes not applied, 2 environment or report folder refused, 3 PITR not
enabled, 4 not frozen, 5 decisions missing or invalid.

Usage (table names exported in the shell):
    python -m migrations.participation_fold.fold_participation --env prod --report ~/sportsmanage-exports/prod-<ts>
    python -m migrations.participation_fold.fold_participation --env prod --decisions decisions.json \
        --execute --function jmanage-api-prod --expect-digest <sha> --i-have-owner-ok
"""
import argparse
import json
import os
import sys
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from migrations.participation_fold import common, fold_model  # noqa: E402

BOGOTA = ZoneInfo("America/Bogota")
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
REPORT_FILES = ("conflicts.md", "decisions.json", "plan.json")

# The owner's words for the stats and the two sides of a conflict (conflicts.md).
STAT_LABELS = {"goals": "Goles", "assists": "Asistencias", "yellow_card": "Tarjeta amarilla",
               "red_card": "Tarjeta roja", "mvp": "MVP (figura)", "late": "Llegó tarde"}
SIDE_LABELS = {"booker": "Reportes (asistencia)", "lineup": "Convocatoria"}
COUNT_LABELS = {
    "rsvp_only": "Confirmados sin registro de asistencia",
    "booker_only": "Con asistencia registrada y sin confirmación (se retiraron con datos)",
    "rsvp_and_booker": "Confirmados con asistencia registrada",
    "lineup_merged_into_booker": "Convocados con asistencia registrada (se unen en una fila)",
    "lineup_user_without_booker": "Convocados sin registro de asistencia",
    "guest": "Convocados sin cuenta (invitados)",
}


# ── report folder ──

def _check_report_folder(path: str) -> int:
    folder = os.path.abspath(os.path.expanduser(path))
    if os.path.commonpath([folder, REPO_ROOT]) == REPO_ROOT:
        print("ABORT: the report holds personal data: write it outside the repo (e.g. ~/sportsmanage-exports).")
        return common.EXIT_ENV
    existing = [name for name in REPORT_FILES if os.path.exists(os.path.join(folder, name))]
    if existing:
        print(f"ABORT: the report folder already has {', '.join(existing)}: use a new folder.")
        return common.EXIT_ENV
    return common.EXIT_OK


# ── conflicts.md (PII: player names; only in the private report) ──

def _when(start_at: Any) -> tuple[str, str]:
    """(sort key, "YYYY-MM-DD HH:MM" in America/Bogota) of an event start."""
    try:
        instant = datetime.fromisoformat(str(start_at).replace("Z", "+00:00"))
    except ValueError:
        return "9999", "sin fecha"
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=BOGOTA)
    local = instant.astimezone(BOGOTA)
    return local.isoformat(), local.strftime("%Y-%m-%d %H:%M")


def _cell(value: Any) -> str:
    if isinstance(value, bool):
        return "Sí" if value else "No"
    return str(value).replace("|", "\\|").replace("\n", " ")


def render_conflicts(plan: fold_model.FoldPlan, events: dict[str, dict], competitions: dict[str, dict], *,
                     env: str, digest: str, generated_at: str) -> str:
    pairs: dict[str, list[dict]] = {}
    for conflict in plan.conflicts:
        pairs.setdefault(conflict["key"], []).append(conflict)
    sections = []
    for key, fields in pairs.items():
        item = events.get(fields[0]["event_id"], {})
        sort_key, when = _when(item.get("start_at"))
        name = plan.targets.get(key, {}).get("name") or "(sin nombre)"
        sections.append((sort_key, str(item.get("title") or ""), name, key, when, item, fields))
    sections.sort(key=lambda s: s[:4])
    review = sum(1 for c in plan.conflicts if c["review"])
    by_field = {stat: sum(1 for c in plan.conflicts if c["field"] == stat) for stat in STAT_LABELS}

    lines = [
        "# Revisión de estadísticas: Reportes (asistencia) frente a Convocatoria",
        "",
        f"Entorno: **{env}**. Generado: {generated_at} (hora Bogotá). Huella del plan: `{digest}`.",
        "",
        "Hoy cada partido guarda las estadísticas de un jugador en dos lugares: los **Reportes (asistencia)**, "
        "que es lo que muestran todas las pantallas y reportes del club, y la **Convocatoria** del partido. "
        "Al unirlos queda una sola copia. Esta lista muestra los casos en que las dos copias no coinciden.",
        "",
        "## Resumen",
        "",
        "| Tipo | Cantidad |",
        "|---|---|",
        f"| Pares jugador-partido con diferencias | {len(pairs)} |",
        f"| Estadísticas con diferencias | {len(plan.conflicts)} |",
        f"| Marcadas **revisar** (la Convocatoria tiene un dato y los Reportes no) | {review} |",
    ]
    lines += [f"| Diferencias en {label} | {by_field[stat]} |" for stat, label in STAT_LABELS.items()
              if by_field[stat]]
    lines += ["", "Personas por tipo (toda la unión, no solo las diferencias):", "", "| Tipo | Cantidad |", "|---|---|"]
    lines += [f"| {label} | {plan.counts.get(kind, 0)} |" for kind, label in COUNT_LABELS.items()]
    lines += [
        "",
        "## Cómo decidir",
        "",
        f"1. Por defecto se conserva el valor de **{SIDE_LABELS['booker']}**: es el que el club ya ve hoy, así "
        "que ningún número cambia en pantalla.",
        "2. Revise sobre todo las filas marcadas **revisar**: allí la Convocatoria tiene un dato (un gol, una "
        "tarjeta, MVP) que los Reportes no tienen, y por defecto ese dato se descarta.",
        "3. Para cambiar una decisión, abra `decisions.json` (en esta misma carpeta) y busque la **Clave** del "
        "jugador y partido. Cada clave admite uno de estos valores:",
        f"   - `\"booker\"`: conservar los valores de {SIDE_LABELS['booker']}; es el valor por defecto;",
        f"   - `\"lineup\"`: usar los valores de {SIDE_LABELS['lineup']};",
        "   - por estadística, por ejemplo `{\"goals\": \"lineup\", \"mvp\": \"booker\"}` (las estadísticas que no "
        "nombre se quedan con los Reportes). Nombres: "
        + ", ".join(f"`{stat}` = {label}" for stat, label in STAT_LABELS.items()) + ".",
        "4. Guarde el archivo y avise; si prefiere, diga las decisiones y se escriben por usted.",
        "",
    ]
    if not sections:
        lines += ["No hay diferencias entre las dos copias.", ""]
    for number, (_, title, name, key, when, item, fields) in enumerate(sections, 1):
        competition = competitions.get(item.get("competition_id") or "", {}).get("name")
        lines += [
            f"## {number}. {when} · {_cell(title or '(sin título)')}"
            + (" · revisar" if any(c["review"] for c in fields) else ""),
            "",
            f"- Jugador: **{_cell(name)}**",
        ]
        if competition:
            lines.append(f"- Competencia: {_cell(competition)}")
        lines += [
            f"- Convocado: {_cell(bool(fields[0]['called_up']))}",
            f"- Clave: `{key}`",
            "",
            f"| Estadística | {SIDE_LABELS['booker']} | {SIDE_LABELS['lineup']} | Se conserva | Revisar |",
            "|---|---|---|---|---|",
        ]
        for c in fields:
            lines.append(f"| {STAT_LABELS[c['field']]} | {_cell(c['booker'])} | {_cell(c['lineup'])} | "
                         f"{SIDE_LABELS[c['decision']]} | {'**revisar**' if c['review'] else ''} |")
        lines.append("")
    return "\n".join(lines)


def _decisions_template(plan: fold_model.FoldPlan) -> str:
    keys = sorted({c["key"] for c in plan.conflicts})
    return json.dumps({key: plan.decisions.get(key, "booker") for key in keys}, indent=2, ensure_ascii=False) + "\n"


def _plan_json(plan: fold_model.FoldPlan, *, env: str, digest: str, generated_at: str) -> str:
    body = {"env": env, "generated_at": generated_at, "digest": digest, "counts": plan.counts, "notes": plan.notes,
            "conflicts": plan.conflicts, "decisions": plan.decisions, "missing_decisions": plan.missing_decisions,
            "targets": [plan.targets[rid] for rid in sorted(plan.targets)], "creates": plan.creates,
            "updates": plan.updates, "deletes": plan.deletes, "event_writes": plan.event_writes}
    return json.dumps(common.to_plain(body), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


# ── stdout (ids, field names and counts only) ──

def _print_plan(plan: fold_model.FoldPlan, digest: str) -> None:
    print("Counts:")
    for kind, count in plan.counts.items():
        print(f"  {kind}: {count}")
    print("Notes (ids):")
    for kind, ids in plan.notes.items():
        common.show(kind, ids)
    print("Conflicts (pair, field; default: the attendance value):")
    common.show("conflict", [f"{c['key']} {c['field']}{' review' if c['review'] else ''}" for c in plan.conflicts],
                limit=200)
    print(f"digest={digest}")


def execute_plan(plan: fold_model.FoldPlan, names: dict[str, str], stored_rows: dict[str, dict],
                 stored_events: dict[str, dict]) -> dict[str, dict[str, list[str]]]:
    """Write the plan: updates and creates first, then the event writes (`lineup_saved_at`), deletes last. Every
    write is conditioned on the item as read (or `attribute_not_exists(id)` for a create), so it never overwrites
    an app write; a failed condition is a `conflict` and nothing is written for that item."""
    rows_table, events_table = names["Participation"], names["ClubEvent"]
    first = [(u["id"], "update", common.update_kwargs(u["id"], u["set"], u["remove"], stored_rows.get(u["id"])))
             for u in plan.updates]
    first += [(c["id"], "put", {"Item": c, "ConditionExpression": "attribute_not_exists(#id)",
                                "ExpressionAttributeNames": {"#id": "id"}}) for c in plan.creates]
    results = {"rows": common.write_all(rows_table, first)}
    results["events"] = common.write_all(events_table, [
        (w["id"], "update", common.update_kwargs(w["id"], w["set"], w.get("remove", ()), stored_events.get(w["id"])))
        for w in plan.event_writes])
    results["deletes"] = common.write_all(rows_table, [
        (d["id"], "delete", common.delete_kwargs(d["id"], stored_rows.get(d["id"]))) for d in plan.deletes])
    return results


def run(env: str, *, report: str | None = None, execute: bool = False, decisions_file: str | None = None,
        function: str | None = None, expect_digest: str | None = None, owner_ok: bool = False,
        read_lambda_env=common.lambda_environment, now: str | None = None) -> int:
    names = common.table_names(common.TABLES)
    code = common.check_environment(names, env)
    if code:
        return code
    if execute and not owner_ok:
        print("ABORT: --execute writes ClubEvent and Participation: it needs the owner's OK (--i-have-owner-ok).")
        return common.EXIT_ENV
    if execute and not expect_digest:
        print("ABORT: --execute needs --expect-digest <the digest of the frozen dry run>.")
        return common.EXIT_ENV
    code = common.check_pitr(names.values())
    if code:
        return code
    if execute:
        code = common.check_frozen(read_lambda_env(function) if function else None, names,
                                   ("ClubEvent", "Participation"))
        if code:
            return code
        if not decisions_file:
            print("ABORT: --execute needs --decisions <decisions.json> (every conflict decided).")
            return common.EXIT_DECISIONS
    decisions: dict[str, Any] = {}
    if decisions_file:
        loaded = common.load_decisions(decisions_file)
        if loaded is None:
            return common.EXIT_DECISIONS
        try:
            decisions = fold_model.normalize_decisions(loaded)
        except ValueError as exc:
            print(f"ABORT: {exc}")
            return common.EXIT_DECISIONS
    if report:
        code = _check_report_folder(report)
        if code:
            return code
    now = now or datetime.now(timezone.utc).isoformat()
    events = common.scan_all(names["ClubEvent"])
    rows = common.scan_all(names["Participation"])
    roster = {r["id"]: r for r in common.scan_all(names["ClubRosterEntry"])}
    competitions = {c["id"]: c for c in common.scan_all(names["ClubTournament"])}
    print(f"Scanned: {len(events)} events, {len(rows)} participation rows, {len(roster)} roster entries, "
          f"{len(competitions)} competitions")
    plan = fold_model.build(events, roster, rows, decisions, now)
    digest = fold_model.digest(plan)
    _print_plan(plan, digest)
    if report:
        folder = common.private_folder(report)
        generated_at = _when(now)[1]
        by_id = {e["id"]: e for e in events}
        common.write_private(os.path.join(folder, "conflicts.md"), render_conflicts(
            plan, by_id, competitions, env=env, digest=digest, generated_at=generated_at))
        common.write_private(os.path.join(folder, "decisions.json"), _decisions_template(plan))
        common.write_private(os.path.join(folder, "plan.json"), _plan_json(plan, env=env, digest=digest,
                                                                           generated_at=now))
        print(f"Report written to {folder} (personal data: keep it outside the repo).")
    if decisions_file and plan.missing_decisions:
        common.show("conflict pairs without a decision", plan.missing_decisions, limit=200)
    if not execute:
        print("[DRY RUN] Nothing written.")
        return common.EXIT_OK
    if plan.missing_decisions:
        print("ABORT: every conflict pair needs a decision in the decisions file.")
        return common.EXIT_DECISIONS
    if digest != expect_digest:
        print(f"ABORT: the plan changed since the dry run (expected {expect_digest}, fresh {digest}). "
              "Run the dry run again and check what changed.")
        return common.EXIT_DRIFT
    results = execute_plan(plan, names, {r["id"]: r for r in rows}, {e["id"]: e for e in events})
    print(f"written: {len(results['rows']['ok'])} rows updated or created, {len(results['events']['ok'])} events "
          f"(lineup_saved_at, or rollback marks removed), {len(results['deletes']['ok'])} rows deleted")
    failed = False
    for part, outcome in results.items():
        for kind in ("conflict", "error"):
            if outcome[kind]:
                failed = True
                common.show(f"{part} {kind}", outcome[kind])
    if failed:
        print("INCOMPLETE: some writes did not apply (listed above). Stay frozen, run the dry run again and "
              "rerun with its digest: the rerun writes only what is left.")
        return common.EXIT_DRIFT
    print(f"done digest={digest}")
    return common.EXIT_OK


def main() -> None:
    parser = argparse.ArgumentParser(description="Fold participants, attendance and lineup into Participation "
                                                 "(dry run by default)")
    parser.add_argument("--env", choices=("dev", "prod"), required=True)
    parser.add_argument("--report", help="Folder (outside the repo) for conflicts.md, decisions.json, plan.json")
    parser.add_argument("--decisions", help="decisions.json (the owner's conflict decisions; required to execute)")
    parser.add_argument("--execute", action="store_true", help="Write the plan (only while frozen)")
    parser.add_argument("--function", help="API Lambda name (read-only check of EVENT_WRITES for --execute)")
    parser.add_argument("--expect-digest", help="The digest printed by the frozen dry run (required to execute)")
    parser.add_argument("--i-have-owner-ok", dest="owner_ok", action="store_true",
                        help="The owner approved this cutover slot (required to execute)")
    args = parser.parse_args()
    sys.exit(run(args.env, report=args.report, execute=args.execute, decisions_file=args.decisions,
                 function=args.function, expect_digest=args.expect_digest, owner_ok=args.owner_ok))


if __name__ == "__main__":
    main()
