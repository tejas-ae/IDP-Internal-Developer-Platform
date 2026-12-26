"""The way to a private database: through the cluster, encrypted from end to end, and gone afterwards.

The PostgreSQL behind it is the one that apps are tested with. AWS and the cluster are simulated.
"""

import base64
import contextlib
import json
import socket
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from platform_core import app_database, database_access
from platform_core.web_identity import AwsFailure

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_own_app as job  # noqa: E402

APP, REQUEST, DATABASE = (str(uuid4()) for _ in range(3))
NETWORKS = ["192.0.2.0/25", "192.0.2.128/25"]


@pytest.fixture
def cluster(monkeypatch):
    """What was applied and deleted, in order. `fail` names a kind that the cluster does not take."""
    world = SimpleNamespace(applied=[], deleted=[], ready=0, fail=None)

    def apply(value):
        if value["kind"] == world.fail:
            raise RuntimeError("simulated")
        world.applied.append(value)

    def kube(arguments, **_):
        if arguments[0] == "delete":
            world.deleted.append((arguments[1], arguments[2]))
        return SimpleNamespace(returncode=world.ready, stdout="")

    monkeypatch.setattr(database_access, "apply", apply)
    monkeypatch.setattr(database_access, "ensure_owned", lambda value: None)
    monkeypatch.setattr(database_access, "kube", kube)
    return world


def instance(**changes):
    return {
        "DBInstanceStatus": "available",
        "Endpoint": {"Address": "idp-1.abc.us-east-1.rds.amazonaws.com", "Port": 5432},
        "MasterUserSecret": {"SecretArn": "arn:aws:secretsmanager:us-east-1:111122223333:secret:rds!db-1-x"},
        "DBSubnetGroup": {"Subnets": [{"SubnetIdentifier": "subnet-b"}, {"SubnetIdentifier": "subnet-a"}]},
    } | changes


@pytest.fixture
def aws(monkeypatch):
    world = SimpleNamespace(database=instance(), asked=[])

    def answer(arguments):
        world.asked.append(arguments)
        if arguments[0] == "ec2":
            return {"Subnets": [{"CidrBlock": cidr} for cidr in reversed(NETWORKS)]}
        if world.database is None:
            raise AwsFailure("DBInstanceNotFound")
        return {"DBInstances": [world.database]}

    monkeypatch.setattr(database_access, "operator_call", answer)
    return world


def test_aws_says_where_the_database_is(aws):
    found = database_access.server(DATABASE)
    assert found["address"].startswith("idp-1.") and found["networks"] == NETWORKS
    assert aws.asked[0][-1] == "idp-" + DATABASE.replace("-", "")
    aws.database = instance(DBInstanceStatus="deleting")
    with pytest.raises(database_access.NoAnswer):
        database_access.server(DATABASE)
    aws.database = None
    assert database_access.server(DATABASE) is None


def test_the_password_of_the_administrator_is_kept_out_of_every_log(monkeypatch, tmp_path):
    def run(arguments, **options):
        assert options["capture_output"] and "secretsmanager" in arguments
        return SimpleNamespace(
            returncode=0, stdout=json.dumps({"username": "app", "password": "very secret"})
        )

    monkeypatch.setattr(database_access, "select_profile", lambda root: None)
    monkeypatch.setattr(database_access, "signed_in_run", run)
    monkeypatch.setattr("platform_core.cloud_bootstrap.PRIVATE", tmp_path)
    assert database_access.administrator_password("arn") == "very secret"
    assert not list(tmp_path.rglob("*"))
    monkeypatch.setattr(database_access, "signed_in_run", lambda *a, **k: SimpleNamespace(returncode=254))
    with pytest.raises(database_access.NoAnswer):
        database_access.administrator_password("arn")


def test_the_rule_opens_one_port_for_one_app():
    rule = database_access.rule(APP, NETWORKS)
    assert rule["spec"]["podSelector"] == {"matchLabels": {"idp.local/service-id": APP}}
    names, database = rule["spec"]["egress"]
    assert {p["port"] for p in names["ports"]} == {53}
    assert database == {
        "to": [{"ipBlock": {"cidr": cidr}} for cidr in NETWORKS],
        "ports": [{"protocol": "TCP", "port": 5432}],
    }
    # Whoever looks for leftovers of the app finds the rule by its label.
    assert rule["metadata"]["labels"]["idp.local/service-id"] == APP and rule["spec"]["ingress"] == []


def test_the_secret_belongs_to_one_request_of_one_app():
    values = app_database.settings("host", "app_x", "very secret")
    made = database_access.secret(APP, REQUEST, values)
    assert made["metadata"]["name"] == app_database.secret_name(REQUEST)
    assert made["metadata"]["labels"]["idp.local/service-id"] == APP
    read = {key: base64.b64decode(value).decode() for key, value in made["data"].items()}
    assert read.pop("database-ca.pem").count("BEGIN CERTIFICATE") == 3 and read == values


def test_the_relay_is_a_small_stranger_in_the_cluster():
    pod = database_access.relay("database-relay-1", "host")["spec"]
    [container] = pod["containers"]
    assert pod["securityContext"]["runAsNonRoot"] and not pod["automountServiceAccountToken"]
    assert container["securityContext"]["readOnlyRootFilesystem"] and pod["activeDeadlineSeconds"] <= 900
    assert "@sha256:" in container["image"] and "env" not in container


@pytest.mark.parametrize("trouble", ["NetworkPolicy", "Pod", "never ready", "inside"])
def test_the_relay_is_gone_afterwards_whatever_happens(cluster, monkeypatch, trouble):
    monkeypatch.setattr(database_access, "forwarded", lambda pod: contextlib.nullcontext(1234))
    cluster.fail, cluster.ready = trouble, int(trouble == "never ready")
    with pytest.raises(RuntimeError):
        with database_access.way("host", NETWORKS):
            raise RuntimeError("the work inside failed")
    [(first, name), (second, same)] = cluster.deleted
    assert {first, second} == {"pod", "networkpolicy"} and name == same
    assert {value["metadata"]["name"] for value in cluster.applied} <= {name}


@pytest.fixture
def database(monkeypatch, tmp_path):
    """A real PostgreSQL with encryption, and in front of it the program that runs in the relay."""
    name, master = "database-access-" + uuid4().hex[:12], app_database.new_password()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        near = probe.getsockname()[1]
    job.docker("network", "create", name)
    process = None
    try:
        _, file = job.start_database(name, uuid4(), tmp_path, master, ["-p", "127.0.0.1::5432"])
        far = job.docker("port", name + "-database", "5432").stdout.strip().rsplit(":", 1)[1]
        process = subprocess.Popen([sys.executable, "-c", database_access.RELAY, "127.0.0.1", far, str(near)])
        for _ in range(100):
            with contextlib.suppress(OSError):
                socket.create_connection(("127.0.0.1", near)).close()
                break
            time.sleep(0.05)
        monkeypatch.setattr(database_access, "CERTIFICATES", file)
        monkeypatch.setattr(database_access, "way", lambda address, networks: contextlib.nullcontext(near))
        monkeypatch.setattr(database_access, "administrator_password", lambda secret: master)
        monkeypatch.setattr(
            database_access,
            "server",
            lambda id: {"address": "database", "secret": "arn", "networks": NETWORKS},
        )
        yield SimpleNamespace(near=near, master=master)
    finally:
        if process:
            process.kill()
            process.wait()
        job.docker("rm", "-f", name + "-database", check=False)
        job.docker("network", "rm", name, check=False)


def found(cluster):
    """What the app would read from its Secret."""
    [secret] = [value for value in cluster.applied if value["kind"] == "Secret"]
    return {key: base64.b64decode(value).decode() for key, value in secret["data"].items()}


@pytest.mark.integration
def test_an_app_gets_in_and_can_be_shut_out_again(database, cluster):
    database_access.connect(APP, REQUEST, DATABASE)
    assert [value["kind"] for value in cluster.applied] == ["NetworkPolicy", "Secret"]
    values = found(cluster)

    def app(**options):
        sign_in = (values["PGHOST"], values["PGUSER"], values["PGPASSWORD"])
        return database_access.signed_in(database.near, *sign_in, seconds=0, **options)

    with app() as connection:
        assert app_database.works(connection, values["PGUSER"])
        connection.execute("CREATE TABLE notes AS SELECT 'kept'::text AS text")
    # Once more, as after an interruption. The first password is worth nothing then.
    cluster.applied.clear()
    database_access.connect(APP, REQUEST, DATABASE)
    with pytest.raises(database_access.NoAnswer):
        app()
    values = found(cluster)
    with app() as connection:
        assert connection.execute("SELECT text FROM notes").fetchone() == ("kept",)
    database_access.lock(APP, DATABASE)
    with pytest.raises(database_access.NoAnswer):
        app()


@pytest.mark.integration
def test_a_stranger_in_between_is_noticed(database, monkeypatch, tmp_path):
    """The certificate has to name the database, and AWS has to have signed it."""
    sign_in = (app_database.ADMINISTRATOR, database.master)
    database_access.signed_in(database.near, "database", *sign_in, seconds=0).close()
    with pytest.raises(database_access.NoAnswer) as refused:
        database_access.signed_in(database.near, "another", *sign_in, seconds=0)
    assert "certificate" in str(refused.value.__cause__)
    other = tmp_path / "other.pem"
    other.write_text(job.certificate("database")[1])
    monkeypatch.setattr(database_access, "CERTIFICATES", other)
    with pytest.raises(database_access.NoAnswer) as refused:
        database_access.signed_in(database.near, "database", *sign_in, seconds=0)
    assert "certificate" in str(refused.value.__cause__)


def test_nothing_reaches_the_cluster_if_the_database_does_not_answer(cluster, aws, monkeypatch):
    @contextlib.contextmanager
    def closed(address, networks):
        raise database_access.NoAnswer("the_relay_did_not_start_in_the_cluster")
        yield

    monkeypatch.setattr(database_access, "way", closed)
    with pytest.raises(database_access.NoAnswer):
        database_access.connect(APP, REQUEST, DATABASE)
    aws.database = None
    with pytest.raises(database_access.NoAnswer):
        database_access.connect(APP, REQUEST, DATABASE)
    # A database that is gone took its users with it, so there is nothing to lock.
    database_access.lock(APP, DATABASE)
    assert cluster.applied == []
