#!/usr/bin/env python3
"""Fold the per-person event data into one Participation row per (event, person) (plan participation-fold-in,
P0.4). In P0 this is a DRY RUN only: it never writes a table.

  1. prints the table names (exit 2 when one is missing, they mix dev and prod, or do not match --env);
  2. point-in-time recovery must be ENABLED on ClubEvent, Participation, ClubRosterEntry, ClubTournament (exit 3);
  3. strongly consistent scans, the fold plan with the default decisions (D8: the attendance value wins);
  4. prints counts, note lists and conflicts: ids, field names and counts only, never names or values;
  5. with --report <dir> (a 0700 folder outside the repo) writes, 0600: conflicts.md (the owner's review, in
     Spanish), decisions.json (a template: "booker" for every conflicting pair) and plan.json (the full plan).
`--execute` is refused (exit 2): it is available from P1.
Exit codes: 0 ok, 2 environment or report folder refused, 3 PITR not enabled.

Usage (table names exported in the shell):
    python -m migrations.participation_fold.fold_participation --env prod --report ~/sportsmanage-exports/prod-<ts>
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


def run(env: str, *, report: str | None = None, execute: bool = False, now: str | None = None) -> int:
    if execute:
        print("ABORT: --execute is available from P1; this release is a dry run only.")
        return common.EXIT_ENV
    names = common.table_names(common.TABLES)
    code = common.check_environment(names, env)
    if code:
        return code
    code = common.check_pitr(names.values())
    if code:
        return code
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
    plan = fold_model.build(events, roster, rows, {}, now)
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
    print("[DRY RUN] Nothing written.")
    return common.EXIT_OK


def main() -> None:
    parser = argparse.ArgumentParser(description="Fold participants, attendance and lineup into Participation "
                                                 "(P0: dry run only)")
    parser.add_argument("--env", choices=("dev", "prod"), required=True)
    parser.add_argument("--report", help="Folder (outside the repo) for conflicts.md, decisions.json, plan.json")
    parser.add_argument("--execute", action="store_true", help="Refused in P0 (available from P1)")
    args = parser.parse_args()
    sys.exit(run(args.env, report=args.report, execute=args.execute))


if __name__ == "__main__":
    main()
