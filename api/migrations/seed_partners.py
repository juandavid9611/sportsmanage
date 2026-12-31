#!/usr/bin/env python3
"""
Script: seed the four partners ("aliados") of CD Vittoria in a DEV account

Creates, linked and active in the given club account, the partners that do not exist there yet (matched by name):
La Oficina, FL Shop 10 and Vass Red (comercial) and Elite Motion Lab (salud). Idempotent: running it twice creates
nothing the second time. It never invites anybody: invite users from Aliados in the dashboard (or the API), which
also shows the link to share. Fictitious players for the physiotherapy phase come with that phase.

Refuses to run when ENV is prod or a partner table name looks like production. Dry run by default.

Usage:
    python migrations/seed_partners.py --account-id <club account id>             # dry run
    python migrations/seed_partners.py --account-id <club account id> --execute
"""

import argparse
import os
import sys

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

SEED_PARTNERS = [
    {"name": "La Oficina", "type": "comercial",
     "description": "Convenio con descuentos para jugadores y miembros del club."},
    {"name": "FL Shop 10", "type": "comercial",
     "description": "Tienda deportiva aliada: indumentaria y accesorios con precio de convenio."},
    {"name": "Vass Red", "type": "comercial",
     "description": "Proteínas y suplementos con descuento para el club."},
    {"name": "Elite Motion Lab", "type": "salud",
     "description": "Fisioterapia. Departamento médico oficial del club."},
]


DEV_MARKER = "-dev"  # CDK names the dev stack's tables JmanageInfraStack-dev-...; prod's are JmanageInfraStack-...


def refuse_production() -> None:
    """Allowlist, not blocklist: seed only when EVERY partner table is a dev table. Prod table names carry no "prod"
    and ENV is only set inside the Lambda, so anything that is not clearly dev is refused."""
    names = [os.environ.get(v, "") for v in ("PARTNER_TABLE_NAME", "PARTNER_LINK_TABLE_NAME", "PARTNER_USER_TABLE_NAME")]
    if not all(names):
        sys.exit("Set PARTNER_TABLE_NAME, PARTNER_LINK_TABLE_NAME and PARTNER_USER_TABLE_NAME (dev tables).")
    if os.environ.get("ENV", "").lower() == "prod" or not all(DEV_MARKER in n for n in names):
        sys.exit(f"Refusing to seed: every partner table name must contain '{DEV_MARKER}' (dev stack). Got: {names}")


def plan(existing_names: set[str]) -> list[dict]:
    return [p for p in SEED_PARTNERS if p["name"].lower() not in existing_names]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--account-id", required=True, help="the club account the partners are linked to")
    parser.add_argument("--execute", action="store_true", help="write (default: dry run)")
    args = parser.parse_args()
    refuse_production()

    from di import get_partner_service  # noqa: E402 (needs the env above)

    svc = get_partner_service()
    if svc is None:
        sys.exit("Partner service unavailable: check the table env vars.")
    existing = {p["name"].lower() for p in svc.list_for_account(args.account_id)}
    todo = plan(existing)
    print(f"Account {args.account_id}: {len(existing)} partners already, {len(todo)} to create")
    for partner in todo:
        print(f"  {'CREATE' if args.execute else 'would create'} {partner['name']} ({partner['type']})")
        if args.execute:
            svc.create(args.account_id, partner, actor_id="seed_partners")
    if not args.execute:
        print("Dry run: nothing written. Add --execute to write.")


if __name__ == "__main__":
    main()
