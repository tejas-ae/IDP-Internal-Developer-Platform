"""Several programs that renew the same short-lived login in the same moment."""

import subprocess
from types import SimpleNamespace

import pytest

from platform_core import cloud_bootstrap, writer_check

REFUSED = "aws: [ERROR]: An error occurred (429) when calling the CreateOAuth2Token operation: Rate exceeded."
KUBECTL = "Unable to connect to the server: getting credentials: exec: executable aws failed\n" + REFUSED


@pytest.fixture
def program(monkeypatch):
    world = SimpleNamespace(answers=[], started=[], pauses=[])

    def run(command, **options):
        world.started.append(command)
        return subprocess.CompletedProcess(command, *world.answers.pop(0))

    monkeypatch.setattr(subprocess, "run", run)
    world.ask = lambda: cloud_bootstrap.signed_in_run(
        ["aws", "iam", "put-role-policy"], wait=world.pauses.append
    )
    return world


@pytest.mark.parametrize("refused", [REFUSED, KUBECTL, REFUSED.encode()])
def test_a_program_that_could_not_sign_in_is_started_again(program, refused):
    program.answers = [(255, "", refused), (255, "", refused), (0, "{}", "")]
    assert program.ask().returncode == 0
    assert len(program.started) == 3 and program.pauses == [1, 2]


@pytest.mark.parametrize(
    "said",
    [
        "An error occurred (429) when calling the PutRolePolicy operation: Rate exceeded.",
        "An error occurred (AccessDenied) when calling the PutRolePolicy operation",
        "Your session has expired. Please reauthenticate using 'aws login'.",
        "",
        None,
    ],
)
def test_a_request_that_was_sent_is_never_sent_again(program, said):
    program.answers = [(255, "", said)]
    assert program.ask().returncode == 255 and len(program.started) == 1


def test_it_gives_up_after_a_few_seconds(program):
    program.answers = [(255, "", REFUSED)] * 4
    assert program.ask().returncode == 255
    assert len(program.started) == 4 and program.pauses == [1, 2, 4]


def test_the_checks_before_a_removal_use_it_too(program, monkeypatch):
    monkeypatch.setitem(cloud_bootstrap.signed_in_run.__kwdefaults__, "wait", program.pauses.append)
    program.answers = [(255, "", REFUSED), (0, '{"Role": {}}', "")]
    assert writer_check.operator_call(["iam", "get-role", "--role-name", "x"]) == {"Role": {}}
    assert program.pauses == [1]
