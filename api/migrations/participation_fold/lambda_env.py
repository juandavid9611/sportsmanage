#!/usr/bin/env python3
"""Freeze or unfreeze the API Lambda for the participation fold cutover (runbook steps 4 and 10): a checked
read-merge-write of the WHOLE environment map, never a replacement.

  --freeze     sets EVENT_WRITES=frozen
  --unfreeze   removes EVENT_WRITES
Reads the configuration (with its RevisionId), refuses when it has no environment map or lacks one of the
table-name variables the fold scripts use, writes the merged map conditioned on that RevisionId (a concurrent
change makes the update fail instead of being overwritten), waits for the update, reads it back and checks that
every variable is as written. When nothing needs to change it still checks that the last update Succeeded.
Prints variable counts, EVENT_WRITES and AWS error CODES only, never a value or an error message (an AWS message
can echo the request, and the map holds secrets). Nothing is written to disk.

Exit codes (the runbook's stop rules depend on them):
  0  done (or nothing to change and the function is in a good state)
  2  NOTHING WRITTEN: refused before the update, a failure before anything was sent (reading the configuration,
     no region), or AWS rejected the update itself (InvalidParameterValue, AccessDenied, Validation, NotFound);
     fix the cause and run it again
  1  WRITTEN, but the map read back differs from the one written: do not rerun, stop and tell the owner
  6  the update may have been applied: it failed with a timeout or connection error, a PreconditionFailed or
     ResourceConflict (a retry after the first attempt landed), throttling or another error; or waiting or reading
     it back failed, or the last update is Failed. The state is unknown: do not rerun, stop and tell the owner
  7  an unexpected failure (possibly written): do not rerun, stop and tell the owner

Usage:
    python -m migrations.participation_fold.lambda_env --function jmanage-api-prod --freeze
    python -m migrations.participation_fold.lambda_env --function jmanage-api-prod --unfreeze
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from botocore.exceptions import BotoCoreError, ClientError  # noqa: E402

from migrations.participation_fold import common  # noqa: E402

FLAG = "EVENT_WRITES"
EXIT_OK, EXIT_MISMATCH, EXIT_NOTHING_WRITTEN, EXIT_UNKNOWN_AFTER_WRITE, EXIT_UNEXPECTED = 0, 1, 2, 6, 7


class StepFailed(Exception):
    def __init__(self, step: str, code: str, exit_code: int) -> None:
        super().__init__(step)
        self.step, self.code, self.exit_code = step, code, exit_code


# The update step: AWS rejected the request itself, so it was not applied. Any other failure of the update (a
# BotoCoreError such as a read timeout, a PreconditionFailed or ResourceConflict that a retry gets because the
# first attempt landed, throttling after a lost response) may have been applied.
REJECTED_UPDATE = frozenset({"InvalidParameterValueException", "AccessDeniedException", "ValidationException",
                             "ResourceNotFoundException"})


def _call(step: str, exit_code: int, fn, *, rejected_ok: frozenset | None = None, **kwargs):
    """One AWS call; a failure becomes StepFailed with the error CODE only (never the message or the request).
    With `rejected_ok` (the update), only those codes keep EXIT_NOTHING_WRITTEN; any other failure is unknown."""
    try:
        return fn(**kwargs)
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code") or "ClientError")
        if rejected_ok is not None:
            exit_code = EXIT_NOTHING_WRITTEN if code in rejected_ok else EXIT_UNKNOWN_AFTER_WRITE
        raise StepFailed(step, code, exit_code) from None
    except BotoCoreError as exc:
        if rejected_ok is not None:
            exit_code = EXIT_UNKNOWN_AFTER_WRITE  # the request may have been sent and applied
        raise StepFailed(step, type(exc).__name__, exit_code) from None


def _variables(config: dict) -> dict:
    return ((config.get("Environment") or {}).get("Variables")) or {}


def _settled(client, function: str) -> int:
    """Wait for an update in progress; EXIT_UNKNOWN_AFTER_WRITE when the last update Failed."""
    config = _call("read the configuration", EXIT_NOTHING_WRITTEN, client.get_function_configuration,
                   FunctionName=function)
    if config.get("LastUpdateStatus") == "InProgress":
        _call("wait for the update in progress", EXIT_UNKNOWN_AFTER_WRITE, client.get_waiter("function_updated").wait,
              FunctionName=function)
        config = _call("read the configuration", EXIT_UNKNOWN_AFTER_WRITE, client.get_function_configuration,
                       FunctionName=function)
    status = config.get("LastUpdateStatus") or "Successful"
    if status != "Successful":
        print(f"STOP: the function's last update is {status}. Do not rerun; tell the owner.")
        return EXIT_UNKNOWN_AFTER_WRITE
    return EXIT_OK


def run(function: str, *, freeze: bool, client=None) -> int:
    if client is None:
        import boto3
        client = _call("create the AWS client", EXIT_NOTHING_WRITTEN, boto3.client, service_name="lambda")
    config = _call("read the configuration", EXIT_NOTHING_WRITTEN, client.get_function_configuration,
                   FunctionName=function)
    variables = _variables(config)
    missing = [env_var for env_var in common.TABLES.values() if not variables.get(env_var)]
    if not variables or missing:
        print(f"ABORT: {function} has no environment map or lacks {missing}: wrong function, profile or region? "
              "Nothing written.")
        return EXIT_NOTHING_WRITTEN
    if not config.get("RevisionId"):
        print("ABORT: the configuration has no RevisionId. Nothing written.")
        return EXIT_NOTHING_WRITTEN
    merged = dict(variables)
    if freeze:
        merged[FLAG] = "frozen"
    else:
        merged.pop(FLAG, None)
    print(f"{function}: {len(variables)} variables, {FLAG}={variables.get(FLAG)!r}")
    if merged == variables:
        code = _settled(client, function)
        if code == EXIT_OK:
            print(f"Nothing to change: {FLAG}={merged.get(FLAG)!r}, last update Successful.")
        return code
    _call("update the configuration", EXIT_NOTHING_WRITTEN, client.update_function_configuration,
          rejected_ok=REJECTED_UPDATE, FunctionName=function, Environment={"Variables": merged},
          RevisionId=config["RevisionId"])
    _call("wait for the update", EXIT_UNKNOWN_AFTER_WRITE, client.get_waiter("function_updated").wait,
          FunctionName=function)
    after_config = _call("read the configuration back", EXIT_UNKNOWN_AFTER_WRITE, client.get_function_configuration,
                         FunctionName=function)
    after = _variables(after_config)
    if after != merged:
        changed = sorted(k for k in merged.keys() | after.keys() if merged.get(k) != after.get(k))
        print(f"STOP: the environment read back differs from the one written, variables {changed}. Do not rerun; "
              "tell the owner.")
        return EXIT_MISMATCH
    if (after_config.get("LastUpdateStatus") or "Successful") != "Successful":
        print(f"STOP: the update ended {after_config.get('LastUpdateStatus')}. Do not rerun; tell the owner.")
        return EXIT_UNKNOWN_AFTER_WRITE
    print(f"done: {len(after)} variables, {FLAG}={after.get(FLAG)!r}")
    return EXIT_OK


def safe_run(function: str, *, freeze: bool, client=None) -> int:
    """`run` with every failure turned into a step name and an error code (no message, no traceback)."""
    try:
        return run(function, freeze=freeze, client=client)
    except StepFailed as exc:
        written = "nothing written" if exc.exit_code == EXIT_NOTHING_WRITTEN else "state unknown: do not rerun"
        print(f"STOP: {exc.step} failed ({exc.code}); {written}.")
        return exc.exit_code
    except Exception as exc:  # noqa: BLE001 - never print a message or a traceback (they can hold the env)
        print(f"STOP: unexpected {type(exc).__name__}; the env may be written. Do not rerun; tell the owner.")
        return EXIT_UNEXPECTED


def main() -> None:
    parser = argparse.ArgumentParser(description="Freeze or unfreeze the API Lambda (checked env merge)")
    parser.add_argument("--function", required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--freeze", action="store_true")
    group.add_argument("--unfreeze", action="store_true")
    args = parser.parse_args()
    sys.exit(safe_run(args.function, freeze=args.freeze))


if __name__ == "__main__":
    main()
