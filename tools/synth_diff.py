#!/usr/bin/env python3
"""Offline CDK synth + diff between two checkouts of this repo (no AWS account needed).

    python tools/synth_diff.py --base /path/to/base-checkout --head /path/to/head-checkout
    python tools/synth_diff.py --head .            # only synthesizes head, prints the resources

It imports infra/sportsmanage_infra/sportsmanage_infra_stack.py of each checkout (dev AND prod stack),
synthesizes it with dummy environment variables and a dummy api/lambda_function.zip, and compares
the CloudFormation templates, ignoring asset hashes and S3 keys. Needs `aws-cdk-lib`
(`pip install -r infra/requirements.txt`), nothing else. It never talks to AWS.

Exit codes: 0 = safe to review as a normal PR, 1 = "needs owner review" (something is removed or
would be REPLACED, a table key schema / TableName changed, or an existing table gets more than one
new GSI at once), 2 = the tool itself failed (for example the stack does not synthesize).
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

DUMMY_ENV = {
    "SLACK_WEBHOOK_URL_DEV": "https://example.invalid/dev",
    "ONESIGNAL_APP_ID_DEV": "dummy",
    "ONESIGNAL_REST_API_KEY_DEV": "dummy",
    "SLACK_WEBHOOK_URL_PROD": "https://example.invalid/prod",
    "ONESIGNAL_APP_ID_PROD": "dummy",
    "ONESIGNAL_REST_API_KEY_PROD": "dummy",
    "CDK_DISABLE_VERSION_CHECK": "1",
}

# Properties whose change makes CloudFormation REPLACE the resource (new empty resource, old one
# deleted/orphaned). For a data table that means losing the data path: owner must review.
REPLACEMENT_PROPS = {
    "AWS::DynamoDB::Table": ["KeySchema", "TableName", "LocalSecondaryIndexes"],
    "AWS::Lambda::Function": ["FunctionName"],
    "AWS::S3::Bucket": ["BucketName"],
    "AWS::Cognito::UserPool": ["Schema", "UsernameAttributes", "AliasAttributes"],
    "AWS::Cognito::UserPoolClient": ["GenerateSecret"],
    "AWS::Events::Rule": ["Name"],
    "AWS::IAM::Role": ["RoleName", "Path"],
}


# --------------------------------------------------------------------------- synthesis (child process)

def _synth_child(root: str, out_json: str) -> None:
    """Runs in a fresh interpreter: synthesize both stacks of the checkout at `root`."""
    root_path = Path(root).resolve()
    infra = root_path / "infra"
    zip_path = root_path / "api" / "lambda_function.zip"
    created_zip = False
    if not zip_path.exists():
        zip_path.parent.mkdir(parents=True, exist_ok=True)
        zip_path.write_bytes(b"dummy")
        created_zip = True
    for key, value in DUMMY_ENV.items():
        os.environ.setdefault(key, value)
    os.chdir(infra)  # the stack reads ../api/lambda_function.zip relative to infra/
    sys.path.insert(0, str(infra))
    try:
        import aws_cdk as cdk
        try:
            from sportsmanage_infra.sportsmanage_infra_stack import SportsManageInfraStack as Stack
        except ImportError:  # a base checkout from before the rename
            from jmanage_infra.jmanage_infra_stack import JmanageInfraStack as Stack

        result = {}
        for env_name, stack_id in (("dev", "JmanageInfraStack-dev"), ("prod", "JmanageInfraStack")):
            outdir = tempfile.mkdtemp(prefix="synth-")
            app = cdk.App(outdir=outdir)
            Stack(app, stack_id, env_name)
            assembly = app.synth()
            result[env_name] = json.loads(Path(assembly.directory, f"{stack_id}.template.json").read_text())
        Path(out_json).write_text(json.dumps(result))
    finally:
        if created_zip:
            zip_path.unlink()


def synth_templates(root) -> dict:
    """Return {"dev": template, "prod": template} for the checkout at `root` (asset hashes normalized)."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp, "templates.json")
        proc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--_synth", str(root), str(out)],
            capture_output=True, text=True,
        )
        if proc.returncode != 0 or not out.exists():
            raise RuntimeError(f"synth failed for {root}:\n{proc.stdout}\n{proc.stderr}")
        return {env: normalize(t) for env, t in json.loads(out.read_text()).items()}


def normalize(node):
    """Drop everything that changes with the asset content (hashes, S3 keys, metadata)."""
    if isinstance(node, dict):
        out = {}
        for key, value in node.items():
            if key == "Metadata" and isinstance(value, dict) and any(k.startswith("aws:asset") for k in value):
                continue
            if key == "S3Key" and isinstance(value, str):
                out[key] = "<asset>"
                continue
            out[key] = normalize(value)
        return out
    if isinstance(node, list):
        return [normalize(v) for v in node]
    if isinstance(node, str) and node.endswith(".zip") and len(node) > 40:
        return "<asset>"
    return node


# --------------------------------------------------------------------------- comparison

def _gsis(resource):
    props = resource.get("Properties", {})
    return {g["IndexName"]: g for g in props.get("GlobalSecondaryIndexes", [])}


def compare(base: dict, head: dict):
    """Return (added, removed, changed, problems) for one environment's two templates."""
    b, h = base.get("Resources", {}), head.get("Resources", {})
    added = sorted(set(h) - set(b))
    removed = sorted(set(b) - set(h))
    changed, problems = [], []

    for lid in removed:
        problems.append(f"{lid} ({b[lid]['Type']}) is REMOVED")

    for lid in sorted(set(b) & set(h)):
        old, new = b[lid], h[lid]
        if old == new:
            continue
        rtype = new["Type"]
        notes = []
        if old["Type"] != rtype:
            problems.append(f"{lid}: type changed {old['Type']} -> {rtype} (replacement)")
        old_props, new_props = old.get("Properties", {}), new.get("Properties", {})
        for prop in REPLACEMENT_PROPS.get(rtype, []):
            if old_props.get(prop) != new_props.get(prop):
                problems.append(f"{lid} ({rtype}): `{prop}` changed -> CloudFormation would REPLACE it")
                notes.append(f"{prop} (replacement)")
        for policy in ("DeletionPolicy", "UpdateReplacePolicy"):
            if old.get(policy) != new.get(policy):
                problems.append(f"{lid}: {policy} changed {old.get(policy)!r} -> {new.get(policy)!r}")
        if rtype == "AWS::DynamoDB::Table":
            og, ng = _gsis(old), _gsis(new)
            for name in sorted(set(og) - set(ng)):
                problems.append(f"{lid}: GSI `{name}` is REMOVED")
            for name in sorted(set(og) & set(ng)):
                if og[name].get("KeySchema") != ng[name].get("KeySchema"):
                    problems.append(f"{lid}: GSI `{name}` changed its key schema")
            new_gsis = sorted(set(ng) - set(og))
            if len(new_gsis) > 1:
                problems.append(
                    f"{lid}: {len(new_gsis)} new GSIs in one change ({', '.join(new_gsis)}); "
                    "DynamoDB allows only ONE GSI creation per update, split it in several PRs/deploys"
                )
            if new_gsis:
                notes.append("new GSI " + ", ".join(new_gsis))
        keys_changed = sorted(k for k in set(old_props) | set(new_props) if old_props.get(k) != new_props.get(k))
        changed.append((lid, rtype, notes, keys_changed))
    return added, removed, changed, problems


def render(results: dict, base_given: bool):
    """results: {env: (added, removed, changed, problems, head_resources)}. Returns (markdown, failed)."""
    lines, failed = ["## CDK synth diff (offline, no AWS)", ""], False
    for env, (added, removed, changed, problems, head_res) in results.items():
        lines.append(f"### Stack `{env}`")
        if not base_given:
            tables = sorted(l for l, r in head_res.items() if r["Type"] == "AWS::DynamoDB::Table")
            lines.append(f"{len(head_res)} resources, {len(tables)} DynamoDB tables (no base given, nothing compared).")
            lines.append("")
            continue
        lines.append(f"- Added: {len(added)}  Removed: {len(removed)}  Changed: {len(changed)}")
        for lid in added:
            lines.append(f"  - ADDED `{lid}` ({head_res[lid]['Type']})")
        for lid, rtype, notes, keys in changed:
            extra = f" [{'; '.join(notes)}]" if notes else ""
            lines.append(f"  - CHANGED `{lid}` ({rtype}): {', '.join(keys) or 'metadata'}{extra}")
        if problems:
            failed = True
            lines.append("")
            lines.append("**NEEDS OWNER REVIEW** (do not merge without the owner):")
            lines.extend(f"  - {p}" for p in problems)
        lines.append("")
    if base_given:
        lines.append("**Result: NEEDS OWNER REVIEW**" if failed else "**Result: OK** (only additions / in-place changes)")
    return "\n".join(lines), failed


def main(argv=None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    if argv and argv[0] == "--_synth":
        _synth_child(argv[1], argv[2])
        return 0
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", help="checkout root of the base tree (omit to only synthesize head)")
    parser.add_argument("--head", default=".", help="checkout root of the head tree (default: .)")
    parser.add_argument("--summary-file", help="also write the markdown report to this file")
    args = parser.parse_args(argv)

    try:
        head = synth_templates(args.head)
        base = synth_templates(args.base) if args.base else None
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    results = {}
    for env, head_tpl in head.items():
        if base:
            results[env] = (*compare(base[env], head_tpl), head_tpl["Resources"])
        else:
            results[env] = ([], [], [], [], head_tpl["Resources"])
    report, failed = render(results, base is not None)
    print(report)
    if args.summary_file:
        Path(args.summary_file).write_text(report + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
