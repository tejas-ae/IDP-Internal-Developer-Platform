"""When a new version counts as not healthy, and what its developer reads then."""

from uuid import uuid4

import httpx
import pytest

from platform_core.endpoint_verification import EndpointRejected
from platform_core.rollout import NotHealthy, why
from scripts import aws_delivery_fixture as cluster

REVISION, BEFORE = "c" * 40, "b" * 40


def application(revision=REVISION, sync="Synced", health="Healthy"):
    return {"status": {"sync": {"revision": revision, "status": sync}, "health": {"status": health}}}


def deployment(asked=2, seen=2, ready=1, reason="NewReplicaSetAvailable"):
    return {
        "metadata": {"generation": asked},
        "spec": {"replicas": 1},
        "status": {
            "observedGeneration": seen,
            "readyReplicas": ready,
            "availableReplicas": ready,
            "conditions": [{"type": "Available"}, {"type": "Progressing", "reason": reason}],
        },
    }


LATE = "ProgressDeadlineExceeded"
WORKS = (application(), deployment())
STARTS = (application(health="Progressing"), deployment(ready=2, reason="ReplicaSetUpdated"))
BROKEN = (application(health="Degraded"), deployment(reason=LATE))
# The version before this one was broken too, and its deployment still says so.
OLD_TROUBLE = (application(BEFORE, health="Degraded"), deployment(reason=LATE))
NOT_SEEN_YET = (application(health="Degraded"), deployment(asked=3, reason=LATE))
NEVER_ASKED = (application(sync="OutOfSync"), deployment())


@pytest.fixture
def wait(monkeypatch):
    def run(*looks):
        looks, now = list(looks), [0]
        monkeypatch.setattr(cluster.time, "sleep", lambda seconds: now.__setitem__(0, now[0] + 60))
        monkeypatch.setattr(cluster.time, "monotonic", lambda: now[0])

        def get(kind, *_):
            app, deployment = looks[0]
            if kind == "application":
                return app
            if len(looks) > 1:
                looks.pop(0)
            return deployment

        monkeypatch.setattr(cluster, "get", get)
        cluster.wait_ready(str(uuid4()), REVISION)
        return now[0]

    return run


@pytest.mark.parametrize(
    "looks,seconds",
    [
        ([WORKS], 0),
        ([STARTS, WORKS], 60),
        ([OLD_TROUBLE, NOT_SEEN_YET, WORKS], 120),
        ([(None, None), (application(), None), WORKS], 120),
    ],
)
def test_the_trouble_of_the_version_before_does_not_count(wait, looks, seconds):
    assert wait(*looks) == seconds


@pytest.mark.parametrize("looks", [[BROKEN, WORKS], [STARTS, BROKEN], [STARTS]])
def test_a_version_that_was_started_and_does_not_work(wait, looks):
    with pytest.raises(NotHealthy):
        wait(*looks)


@pytest.mark.parametrize("looks", [[OLD_TROUBLE], [NEVER_ASKED], [(None, None)]])
def test_a_cluster_that_never_got_the_version_says_nothing_about_it(wait, looks):
    with pytest.raises(RuntimeError) as error:
        wait(*looks)
    assert not isinstance(error.value, NotHealthy)


def container(now=None, before=None):
    return {"status": {"containerStatuses": [{"state": now or {}, "lastState": before or {}}]}}


def ended(code, reason="Error"):
    return {"terminated": {"exitCode": code, "reason": reason}}


RESTARTS = {"waiting": {"reason": "CrashLoopBackOff"}}


@pytest.mark.parametrize(
    "pods,told,sentence",
    [
        ([container(RESTARTS, ended(137, "OOMKilled"))], [], "It needed more than its 256 MB of memory."),
        (
            [container({"running": {}}, ended(143))],
            ["Startup probe failed: HTTP probe failed with statuscode: 503"],
            "GET /healthz answered 503 in the cluster. It has to answer 200.",
        ),
        (
            [container(RESTARTS, ended(1))],
            ['Get "http://10.0.0.7:8080/healthz": dial tcp 10.0.0.7:8080: connect: connection refused'],
            "It ended by itself with exit code 1.",
        ),
        (
            [container({"running": {}}, ended(137))],
            ['Get "http://10.0.0.7:8080/healthz": dial tcp 10.0.0.7:8080: connect: connection refused'],
            "Nothing answered on port 8080.",
        ),
        (
            [container({"running": {}})],
            ['Get "http://10.0.0.7:8080/healthz": context deadline exceeded'],
            "GET /healthz did not answer within 3 seconds.",
        ),
        (
            [container({"waiting": {"reason": "ImagePullBackOff"}})],
            [],
            "The cluster could not load its image.",
        ),
        (
            [{"status": {}}],
            ["0/1 nodes are available: 1 Insufficient memory."],
            "There was not enough room for it in the cluster.",
        ),
        ([], [], "It did not become healthy in time."),
    ],
)
def test_the_developer_reads_what_went_wrong(pods, told, sentence):
    said = why(pods, told, "/healthz", "256")
    assert said == sentence and "10.0.0.7" not in said


def test_a_version_that_only_its_address_does_not_reach():
    healthy = [container({"running": {}})]
    assert why(healthy, [], "/", "256", outside=True).startswith("It runs in the cluster, but its public")
    # What the cluster noted says more than that.
    assert "answered 502" in why(healthy, ["statuscode: 502"], "/", "256", outside=True)


@pytest.fixture
def proven(monkeypatch):
    monkeypatch.syspath_prepend("scripts")
    from aws_release_check import proven

    return proven


def test_a_new_version_may_stumble_while_it_takes_over(proven):
    answers = [
        EndpointRejected("endpoint_not_ready"),
        httpx.ConnectTimeout("lost"),
        EndpointRejected("another_image_is_still_running"),
        "proof",
    ]

    def verify():
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    assert proven(verify, wait=lambda seconds: None) == "proof"


@pytest.mark.parametrize(
    "error,outcome",
    [
        (EndpointRejected("endpoint_not_ready"), NotHealthy),
        (EndpointRejected("selected_application_not_healthy_at_exact_release"), NotHealthy),
        # Nobody knows whether these say anything about the new version.
        (EndpointRejected("another_image_is_still_running"), EndpointRejected),
        (httpx.ConnectTimeout("lost"), httpx.ConnectTimeout),
    ],
)
def test_what_stays_wrong_is_told_apart(proven, error, outcome):
    def verify():
        raise error

    with pytest.raises(outcome):
        proven(verify, patience=-1, wait=pytest.fail)


def test_a_proof_for_something_else_is_refused_at_once(proven):
    def verify():
        raise EndpointRejected("stale_endpoint_request")

    with pytest.raises(EndpointRejected, match="stale_endpoint_request"):
        proven(verify, wait=pytest.fail)
