"""Marker for tests that race real threads against moto.

moto's `transact_write_items` deep-copies every table it touches before applying a transaction and, when the
transaction fails, puts that copy back (moto/dynamodb/models.py). If another thread committed in between, its
write is erased by the restore. Real DynamoDB never does that, so these tests can report outcomes that are
impossible in production (an approved submission whose payment request lost `paid_amount`, two winners, ...).

The rules they guard are covered by the deterministic tests next to them (the "other" writer commits between the
read and the transaction). These threaded variants are kept as an opt-in smoke test:

    RUN_MOTO_THREAD_TESTS=1 make api-test
"""
import os

import pytest

moto_threads = pytest.mark.skipif(
    not os.environ.get("RUN_MOTO_THREAD_TESTS"),
    reason="moto restores a whole-table snapshot when a transaction fails, erasing other threads' writes; "
    "deterministic tests cover the rule. Set RUN_MOTO_THREAD_TESTS=1 to run.",
)
