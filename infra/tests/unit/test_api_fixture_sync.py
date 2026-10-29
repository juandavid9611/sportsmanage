"""The moto fixture of the API tests must mirror the CDK stack (table keys and GSIs).

api/tests/finance/conftest.py::TABLES describes the finance tables for the tests. If someone
changes a table in sportsmanage_infra_stack.py and forgets the fixture, the API tests would pass
against a table that does not exist in AWS. This check runs offline (no AWS): it synthesizes the
stack with tools/synth_diff.py and compares names of GSIs, their keys and the env var of each table.
"""
import ast
import importlib.util
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


def _load_synth_diff():
    spec = importlib.util.spec_from_file_location("synth_diff", REPO / "tools" / "synth_diff.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fixture_tables() -> dict:
    """Evaluate the TABLES literal of api/tests/finance/conftest.py without importing moto/boto3."""
    tree = ast.parse((REPO / "api" / "tests" / "finance" / "conftest.py").read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "TABLES" for t in node.targets):
            return eval(compile(ast.Expression(node.value), "TABLES", "eval"), {"S": "S", "N": "N"})
    raise AssertionError("TABLES not found in api/tests/finance/conftest.py")


def _stack_table(template: dict, construct: str) -> dict:
    # CloudFormation logical id = construct id + 8 hex chars (e.g. BankAccount1A2B3C4D)
    pattern = re.compile(rf"^{re.escape(construct)}[0-9A-F]{{8}}$")
    for logical_id, resource in template["Resources"].items():
        if resource["Type"] == "AWS::DynamoDB::Table" and pattern.match(logical_id):
            return resource
    raise AssertionError(f"table construct {construct!r} not found in the synthesized stack")


def test_api_fixture_tables_match_the_stack():
    template = _load_synth_diff().synth_templates(REPO)["dev"]
    lambda_envs = [
        r["Properties"]["Environment"]["Variables"]
        for r in template["Resources"].values()
        if r["Type"] == "AWS::Lambda::Function" and r["Properties"].get("FunctionName") == "jmanage-api-dev"
    ]
    assert lambda_envs, "API lambda jmanage-api-dev not found in the stack"

    problems = []
    for construct, (env_var, fixture_indexes) in _fixture_tables().items():
        table = _stack_table(template, construct)
        props = table["Properties"]
        if [k["AttributeName"] for k in props["KeySchema"]] != ["id"]:
            problems.append(f"{construct}: the key is not just `id`")
        if env_var not in lambda_envs[0]:
            problems.append(f"{construct}: {env_var} missing from the API Lambda environment")

        types = {a["AttributeName"]: a["AttributeType"] for a in props["AttributeDefinitions"]}
        stack_indexes = {}
        for gsi in props["GlobalSecondaryIndexes"]:
            keys = {k["KeyType"]: k["AttributeName"] for k in gsi["KeySchema"]}
            stack_indexes[gsi["IndexName"]] = (keys["HASH"], keys.get("RANGE"), types[keys["RANGE"]] if "RANGE" in keys else None)

        fixture = {name: (hash_key, range_key, range_type if range_key else None)
                   for name, hash_key, range_key, range_type in fixture_indexes}
        if fixture != stack_indexes:
            problems.append(f"{construct}: GSIs differ. fixture={sorted(fixture.items())} stack={sorted(stack_indexes.items())}")
    assert not problems, "api/tests/finance/conftest.py TABLES is out of sync with the stack:\n" + "\n".join(problems)
