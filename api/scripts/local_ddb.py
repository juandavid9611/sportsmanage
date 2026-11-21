"""Local DynamoDB for tables that are not deployed to dev yet (today: FinanceTournament). LOCAL USE ONLY.

Runs a moto server on 127.0.0.1, creates the table with the same key and GSI as the CDK stack and keeps its items
in a JSON file, so they survive restarts. The local API sends ONLY that table here (see
`repositories/ddb_session.py::local_dynamodb`); users, memberships, payment requests and expenses keep using the real
dev tables, so charges and expenses you create from the screen ARE written to dev.

One-time setup (its own venv: the API venv stays as it is):

    python3.12 -m venv ~/.cache/sportsmanage/local-ddb-venv
    ~/.cache/sportsmanage/local-ddb-venv/bin/pip install "moto[server]==5.2.5"

Run it (leave it running in another terminal):

    ~/.cache/sportsmanage/local-ddb-venv/bin/python api/scripts/local_ddb.py

and add to the LOCAL api/.env (never to a deployed environment):

    FINANCE_TOURNAMENT_TABLE_NAME=local-FinanceTournament
    FINANCE_TOURNAMENT_DDB_ENDPOINT=http://127.0.0.1:8010

The API reloads by itself when a .py file changes; otherwise restart it to read the new .env lines.
"""
import argparse
import json
import os
import signal
import sys
import threading
import time
from pathlib import Path

HOST = "127.0.0.1"  # never listens on the network
TABLES = {
    # table name -> GSIs (name, hash key, range key); mirrors infra `club_table` (key `id`, account_id_index)
    "local-FinanceTournament": [("account_id_index", "account_id", "id")],
}
DEFAULT_DATA = Path.home() / ".cache" / "sportsmanage" / "local-ddb" / "tables.json"


def create_tables(client) -> None:
    existing = set(client.list_tables()["TableNames"])
    for name, gsis in TABLES.items():
        if name in existing:
            continue
        attrs = {"id"} | {k for _, h, r in gsis for k in (h, r) if k}
        client.create_table(
            TableName=name,
            BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": a, "AttributeType": "S"} for a in sorted(attrs)],
            GlobalSecondaryIndexes=[
                {
                    "IndexName": index,
                    "KeySchema": [{"AttributeName": h, "KeyType": "HASH"}]
                    + ([{"AttributeName": r, "KeyType": "RANGE"}] if r else []),
                    "Projection": {"ProjectionType": "ALL"},
                }
                for index, h, r in gsis
            ],
        )


def dump(client) -> dict:
    """Every item of every table, in DynamoDB's typed JSON (Decimals stay exact)."""
    out = {}
    for name in TABLES:
        items, kwargs = [], {"TableName": name}
        while True:
            page = client.scan(**kwargs)
            items.extend(page.get("Items", []))
            if not page.get("LastEvaluatedKey"):
                break
            kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
        out[name] = sorted(items, key=lambda i: i["id"]["S"])
    return out


def load(client, data_file: Path) -> int:
    if not data_file.exists():
        return 0
    data = json.loads(data_file.read_text())
    count = 0
    for name, items in data.items():
        if name not in TABLES:
            continue
        for item in items:
            client.put_item(TableName=name, Item=item)
            count += 1
    return count


def save(client, data_file: Path, last: str | None) -> str:
    text = json.dumps(dump(client), ensure_ascii=False, indent=1, sort_keys=True)
    if text != last:
        data_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = data_file.with_suffix(".tmp")
        tmp.write_text(text)
        tmp.replace(data_file)
    return text


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--port", type=int, default=8010)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA, help=f"JSON file with the items (default {DEFAULT_DATA})")
    args = parser.parse_args()

    try:
        import boto3
        from moto.server import ThreadedMotoServer
    except ImportError:
        sys.exit("Needs moto[server] (see the setup at the top of this file).")

    # Dummy credentials: this client only talks to the local server, real keys are never used here.
    for key in ("AWS_PROFILE", "AWS_SESSION_TOKEN"):
        os.environ.pop(key, None)
    os.environ.update({"AWS_ACCESS_KEY_ID": "local", "AWS_SECRET_ACCESS_KEY": "local", "AWS_DEFAULT_REGION": "us-west-2"})

    server = ThreadedMotoServer(ip_address=HOST, port=args.port)
    server.start()
    endpoint = f"http://{HOST}:{args.port}"
    client = boto3.client("dynamodb", endpoint_url=endpoint, region_name="us-west-2")
    create_tables(client)
    loaded = load(client, args.data)
    print(f"Local DynamoDB on {endpoint} | tables: {', '.join(TABLES)} | {loaded} item(s) loaded from {args.data}")
    print("api/.env (local only):")
    print("  FINANCE_TOURNAMENT_TABLE_NAME=local-FinanceTournament")
    print(f"  FINANCE_TOURNAMENT_DDB_ENDPOINT={endpoint}")
    sys.stdout.flush()

    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    last = save(client, args.data, None)
    while not stop.wait(3):  # saves every few seconds, so even a hard kill loses at most that
        last = save(client, args.data, last)
    save(client, args.data, last)
    server.stop()
    print(f"Saved to {args.data}")


if __name__ == "__main__":
    main()
