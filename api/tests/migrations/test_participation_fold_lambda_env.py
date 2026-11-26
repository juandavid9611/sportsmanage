"""lambda_env.py: the freeze and unfreeze are a checked read-merge-write of the whole Lambda env map, conditioned
on the RevisionId, read back, and never print a value."""
import copy

import pytest

from migrations.participation_fold import common, lambda_env

SECRET = "onesignal-secret-value"
BASE = {"CLUB_EVENT_TABLE_NAME": "t-ClubEvent", "PARTICIPATION_TABLE_NAME": "t-Participation",
        "CLUB_ROSTER_TABLE_NAME": "t-Roster", "CLUB_TOURNAMENT_TABLE_NAME": "t-Tournament",
        "ONESIGNAL_REST_API_KEY": SECRET}


class FakeLambda:
    def __init__(self, variables, *, revision="rev1", lose=None):
        self.variables, self.revision, self.updates, self.lose = copy.deepcopy(variables), revision, [], lose

    def get_function_configuration(self, FunctionName):
        config = {"RevisionId": self.revision}
        if self.variables is not None:
            config["Environment"] = {"Variables": copy.deepcopy(self.variables)}
        return config

    def update_function_configuration(self, FunctionName, Environment, RevisionId):
        assert RevisionId == self.revision
        self.updates.append(copy.deepcopy(Environment["Variables"]))
        self.variables = copy.deepcopy(Environment["Variables"])
        if self.lose:
            self.variables.pop(self.lose)
        self.revision = "rev2"

    def get_waiter(self, name):
        assert name == "function_updated"
        return type("W", (), {"wait": lambda self, FunctionName: None})()


def test_freeze_merges_into_the_whole_map_and_unfreeze_removes_only_the_flag(capsys):
    fake = FakeLambda(BASE)
    assert lambda_env.run("fn", freeze=True, client=fake) == common.EXIT_OK
    assert fake.variables == {**BASE, "EVENT_WRITES": "frozen"}
    assert lambda_env.run("fn", freeze=False, client=fake) == common.EXIT_OK
    assert fake.variables == BASE
    out = capsys.readouterr().out
    assert SECRET not in out and "t-ClubEvent" not in out and "EVENT_WRITES='frozen'" in out


@pytest.mark.parametrize("variables", [None, {}, {k: v for k, v in BASE.items() if k != "PARTICIPATION_TABLE_NAME"}])
def test_a_missing_or_partial_map_is_refused_and_nothing_written(variables, capsys):
    fake = FakeLambda(variables)
    assert lambda_env.run("fn", freeze=True, client=fake) == common.EXIT_ENV
    assert fake.updates == [] and "Nothing written" in capsys.readouterr().out


def test_a_read_back_that_differs_is_a_stop(capsys):
    fake = FakeLambda(BASE, lose="ONESIGNAL_REST_API_KEY")
    assert lambda_env.run("fn", freeze=True, client=fake) == common.EXIT_DRIFT
    out = capsys.readouterr().out
    assert "STOP" in out and "ONESIGNAL_REST_API_KEY" in out and SECRET not in out


def test_nothing_to_change_writes_nothing():
    fake = FakeLambda({**BASE, "EVENT_WRITES": "frozen"})
    assert lambda_env.run("fn", freeze=True, client=fake) == common.EXIT_OK and fake.updates == []


def _client_error(code, message):
    from botocore.exceptions import ClientError
    return ClientError({"Error": {"Code": code, "Message": message}}, "UpdateFunctionConfiguration")


class Failing(FakeLambda):
    def __init__(self, variables, *, fail_update=None, fail_wait=None, status="Successful"):
        super().__init__(variables)
        self.fail_update, self.fail_wait, self.status, self.waited = fail_update, fail_wait, status, 0

    def get_function_configuration(self, FunctionName):
        config = super().get_function_configuration(FunctionName)
        config["LastUpdateStatus"] = self.status
        return config

    def update_function_configuration(self, **kwargs):
        if self.fail_update:
            raise self.fail_update
        super().update_function_configuration(**kwargs)

    def get_waiter(self, name):
        outer = self

        class Waiter:
            def wait(self, FunctionName):
                outer.waited += 1
                if outer.fail_wait:
                    raise outer.fail_wait
                outer.status = "Successful"
        return Waiter()


def test_an_aws_error_prints_the_step_and_code_only_never_the_message(capsys):
    leak = f"Environment variables {{'ONESIGNAL_REST_API_KEY': '{SECRET}'}} exceed 4 KB"
    fake = Failing(BASE, fail_update=_client_error("InvalidParameterValueException", leak))
    assert lambda_env.safe_run("fn", freeze=True, client=fake) == lambda_env.EXIT_NOTHING_WRITTEN
    captured = capsys.readouterr()
    assert SECRET not in captured.out + captured.err and "exceed" not in captured.out
    assert "update the configuration failed (InvalidParameterValueException); nothing written" in captured.out


def test_a_failure_after_the_write_is_unknown_and_an_unexpected_one_is_distinct(capsys):
    fake = Failing(BASE, fail_wait=_client_error("ResourceConflictException", SECRET))
    assert lambda_env.safe_run("fn", freeze=True, client=fake) == lambda_env.EXIT_UNKNOWN_AFTER_WRITE
    fake = Failing(BASE, fail_update=RuntimeError(f"boom {SECRET}"))
    assert lambda_env.safe_run("fn", freeze=True, client=fake) == lambda_env.EXIT_UNEXPECTED
    captured = capsys.readouterr()
    assert SECRET not in captured.out + captured.err and "do not rerun" in captured.out.lower()
    assert len({lambda_env.EXIT_OK, lambda_env.EXIT_MISMATCH, lambda_env.EXIT_NOTHING_WRITTEN,
                lambda_env.EXIT_UNKNOWN_AFTER_WRITE, lambda_env.EXIT_UNEXPECTED}) == 5


def test_nothing_to_change_still_checks_the_last_update(capsys):
    fake = Failing({**BASE, "EVENT_WRITES": "frozen"}, status="InProgress")
    assert lambda_env.safe_run("fn", freeze=True, client=fake) == lambda_env.EXIT_OK and fake.waited == 1
    fake = Failing({**BASE, "EVENT_WRITES": "frozen"}, status="Failed")
    assert lambda_env.safe_run("fn", freeze=True, client=fake) == lambda_env.EXIT_UNKNOWN_AFTER_WRITE
    assert "Failed" in capsys.readouterr().out and fake.updates == []


@pytest.mark.parametrize("error", [
    "ReadTimeout", "PreconditionFailedException", "ResourceConflictException", "TooManyRequestsException"])
def test_an_update_that_may_have_landed_is_unknown_not_nothing_written(error, capsys):
    from botocore.exceptions import ReadTimeoutError
    failure = (ReadTimeoutError(endpoint_url="https://lambda") if error == "ReadTimeout"
               else _client_error(error, SECRET))
    fake = Failing(BASE, fail_update=failure)
    assert lambda_env.safe_run("fn", freeze=True, client=fake) == lambda_env.EXIT_UNKNOWN_AFTER_WRITE
    out = capsys.readouterr().out
    assert "state unknown: do not rerun" in out and SECRET not in out


def test_no_region_is_nothing_written(monkeypatch, capsys):
    import boto3
    from botocore.exceptions import NoRegionError

    def no_region(*args, **kwargs):
        raise NoRegionError()

    monkeypatch.setattr(boto3, "client", no_region)
    assert lambda_env.safe_run("fn", freeze=True) == lambda_env.EXIT_NOTHING_WRITTEN
    assert "create the AWS client failed (NoRegionError); nothing written" in capsys.readouterr().out
