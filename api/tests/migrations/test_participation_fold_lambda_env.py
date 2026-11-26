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
