"""Tactical-board diagrams, one row per exercise of a training session.

They live outside the session item because a session with animated drawings outgrows the 400 KB of a DynamoDB item.
The board JSON is opaque to the API: stored gzipped, as received (no Decimal round trip). Rows are written and deleted
only together with their session (TrainingSessionRepo), so a session never points at a half-written diagram.
"""
import gzip
import hashlib
import json
from typing import Any

from . import ddb_session
from .ddb_batch import batch_get_items
from .ddb_session import training_diagram_table

# One DynamoDB item holds 400 KB; keep headroom for the other attributes.
MAX_STORED_BYTES = 350_000


class DiagramTooLarge(ValueError):
    pass


def diagram_id(session_id: str, exercise_id: str) -> str:
    return f"{session_id}#{exercise_id}"


def diagram_hash(diagram: Any) -> str:
    return hashlib.sha256(json.dumps(diagram, sort_keys=True).encode("utf-8")).hexdigest()


def diagram_row(session_id: str, exercise_id: str, account_id: str, diagram: Any) -> dict[str, Any]:
    body = gzip.compress(json.dumps(diagram, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    if len(body) > MAX_STORED_BYTES:
        raise DiagramTooLarge("A diagram is too large to store; remove steps or freehand drawings")
    return {"id": diagram_id(session_id, exercise_id), "account_id": account_id, "session_id": session_id,
            "exercise_id": exercise_id, "body": body}


def load_diagram(row: dict[str, Any]) -> Any:
    return json.loads(gzip.decompress(bytes(row["body"])))


class TrainingDiagramRepo:
    def get_for_session(self, session_id: str, exercise_ids: list[str], account_id: str) -> dict[str, Any]:
        """{exercise_id: diagram} for the exercises that have a stored diagram."""
        if not exercise_ids:
            return {}
        rows = batch_get_items(
            lambda request: ddb_session.dynamodb.batch_get_item(RequestItems=request),
            training_diagram_table().name,
            [{"id": diagram_id(session_id, e)} for e in exercise_ids],
            consistent_read=True,
        )
        return {
            row["exercise_id"]: load_diagram(row)
            for row in rows if row.get("account_id") == account_id
        }
