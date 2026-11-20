"""Test the race, not the scheduler (no tests in here).

DynamoDB gives no guarantee about WHICH of two concurrent transactions wins, or whether both are cancelled
(`TransactionConflict`). A test that starts two threads and expects "exactly one wins" depends on the thread
scheduler and fails at random. Instead:

* `interleave_before_commit` replays the losing side of a race deterministically: the "old" operation reads
  its state, `rival()` commits first, and only then the old operation tries its transaction.
* The few tests that still use real threads accept EVERY outcome that is valid on DynamoDB and always assert
  the money invariant (see the "_any_valid_outcome" tests).
* `spy_get_item` records how rows were read (e.g. `ConsistentRead`).

See api/CONTRIBUTING.md, "Testing concurrency".
"""
from typing import Callable

from repositories.ddb_transactions import TransactionConflict


def interleave_before_commit(monkeypatch, module, rival: Callable[[], object], log: list | None = None) -> dict:
    """Run `rival()` once, right before the first `transact_write` that `module` performs after this call.

    The operation under test has already read its state when it reaches its transaction, so whatever `rival`
    commits makes that state stale and the transaction must be rejected. `rival` itself may call the same
    service: the hook disarms before running it, so its own transaction goes through untouched.
    Appends ("conflict",) to `log` when the delayed transaction is cancelled. Returns `{"fired": bool}`.
    """
    real = module.transact_write
    state = {"fired": False}

    def transact_write(items):
        if not state["fired"]:
            state["fired"] = True
            rival()
        try:
            return real(items)
        except TransactionConflict:
            if log is not None:
                log.append(("conflict",))
            raise

    monkeypatch.setattr(module, "transact_write", transact_write)
    return state


def spy_get_item(monkeypatch, table, label: str, log: list) -> None:
    """Record ("<label>", id, consistent) for every `table.get_item`, then delegate to the real call."""
    real = table.get_item

    def get_item(**kwargs):
        log.append((label, kwargs["Key"]["id"], bool(kwargs.get("ConsistentRead"))))
        return real(**kwargs)

    monkeypatch.setattr(table, "get_item", get_item)


def reads_after_conflict(log: list) -> list:
    """The `spy_get_item` entries recorded after the first ("conflict",) marker."""
    idx = log.index(("conflict",))
    return [entry for entry in log[idx + 1:] if entry != ("conflict",)]
