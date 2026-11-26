#!/usr/bin/env python3
"""Freeze or unfreeze the API Lambda for the participation fold cutover (runbook steps 4 and 10): a checked
read-merge-write of the WHOLE environment map, never a replacement.

  --freeze     sets EVENT_WRITES=frozen
  --unfreeze   removes EVENT_WRITES
Reads the configuration (with its RevisionId), refuses (exit 2, nothing written) when it has no environment map
or lacks one of the table-name variables the fold scripts use, writes the merged map conditioned on that
RevisionId (a concurrent change makes the update fail instead of being overwritten), waits for the update, reads
it back and checks that every variable is as written (exit 1 and STOP otherwise). Prints variable counts and the
EVENT_WRITES value only, never other values (the map holds secrets). Nothing is written to disk.

Usage:
    python -m migrations.participation_fold.lambda_env --function jmanage-api-prod --freeze
    python -m migrations.participation_fold.lambda_env --function jmanage-api-prod --unfreeze
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from migrations.participation_fold import common  # noqa: E402

FLAG = "EVENT_WRITES"


def run(function: str, *, freeze: bool, client=None) -> int:
    if client is None:
        import boto3
        client = boto3.client("lambda")
    config = client.get_function_configuration(FunctionName=function)
    variables = ((config.get("Environment") or {}).get("Variables")) or {}
    missing = [env_var for env_var in common.TABLES.values() if not variables.get(env_var)]
    if not variables or missing:
        print(f"ABORT: {function} has no environment map or lacks {missing}: wrong function, profile or region? "
              "Nothing written.")
        return common.EXIT_ENV
    if not config.get("RevisionId"):
        print("ABORT: the configuration has no RevisionId. Nothing written.")
        return common.EXIT_ENV
    merged = dict(variables)
    if freeze:
        merged[FLAG] = "frozen"
    else:
        merged.pop(FLAG, None)
    print(f"{function}: {len(variables)} variables, {FLAG}={variables.get(FLAG)!r}")
    if merged == variables:
        print(f"Nothing to change: {FLAG}={merged.get(FLAG)!r}.")
        return common.EXIT_OK
    client.update_function_configuration(FunctionName=function, Environment={"Variables": merged},
                                         RevisionId=config["RevisionId"])
    client.get_waiter("function_updated").wait(FunctionName=function)
    after = ((client.get_function_configuration(FunctionName=function).get("Environment") or {})
             .get("Variables")) or {}
    if after != merged:
        changed = sorted(k for k in merged.keys() | after.keys() if merged.get(k) != after.get(k))
        print(f"STOP: the environment read back differs from the one written, variables {changed}. Tell the owner.")
        return common.EXIT_DRIFT
    print(f"done: {len(after)} variables, {FLAG}={after.get(FLAG)!r}")
    return common.EXIT_OK


def main() -> None:
    parser = argparse.ArgumentParser(description="Freeze or unfreeze the API Lambda (checked env merge)")
    parser.add_argument("--function", required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--freeze", action="store_true")
    group.add_argument("--unfreeze", action="store_true")
    args = parser.parse_args()
    sys.exit(run(args.function, freeze=args.freeze))


if __name__ == "__main__":
    main()
