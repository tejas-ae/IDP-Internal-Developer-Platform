"""Reach a private database from the operator's machine, and open the way to it for one app.

A database has no public address. A small relay in the cluster passes bytes on for as long as the work
takes, and the encryption goes from this machine through the relay to the database. So the relay sees no
password. The administrator's password stays with AWS and is read at the moment when it is needed. The
password of an app exists in one Secret in the cluster and nowhere else.
"""

import base64
import contextlib
import json
import re
import subprocess
import threading
import time
from uuid import UUID, uuid4

import psycopg

from platform_core import app_database as access
from platform_core.cloud_bootstrap import ROOT, signed_in_run
from platform_core.cloud_delivery import APPS, apply, ensure_owned, internet, kube, own, policy, port
from platform_core.cloud_system_network import PREFIX
from platform_core.local_environment import select_profile
from platform_core.web_identity import AwsFailure
from platform_core.writer_check import operator_call

# The public certificates of AWS for the databases of this region.
CERTIFICATES = ROOT / "deploy/aws/rds-us-east-1.crt"
SECONDS = 90
# It listens only inside its own Pod, so nobody else in the cluster can use it.
RELAY = """import socket, sys, threading
address, far, near = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
def carry(a, b):
    try:
        while data := a.recv(65536):
            b.sendall(data)
    except OSError:
        pass
    for end in (a, b):
        try:
            end.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
server = socket.create_server(("127.0.0.1", near))
while True:
    client = server.accept()[0]
    try:
        other = socket.create_connection((address, far), timeout=5)
    except OSError:
        client.close()
        continue
    other.settimeout(None)
    for pair in ((client, other), (other, client)):
        threading.Thread(target=carry, args=pair, daemon=True).start()
"""


class NoAnswer(RuntimeError):
    """The database could not be reached. Nothing was changed."""


def image():
    """The fixed image that the platform's own web service starts from."""
    first = (ROOT / "templates/python-http/Dockerfile").read_text().splitlines()[0]
    return re.fullmatch(r"FROM (python:[0-9a-z.-]+@sha256:[0-9a-f]{64})", first)[1]


def server(database_id):
    """What AWS says about this database now, or None if it does not exist any more."""
    name = "idp-" + UUID(str(database_id)).hex
    try:
        [found] = operator_call(["rds", "describe-db-instances", "--db-instance-identifier", name])[
            "DBInstances"
        ]
    except AwsFailure as error:
        if error.code == "DBInstanceNotFound":
            return None
        raise
    if found["DBInstanceStatus"] in {"creating", "deleting"} or "Endpoint" not in found:
        raise NoAnswer("the_database_is_not_available_right_now")
    subnets = [row["SubnetIdentifier"] for row in found["DBSubnetGroup"]["Subnets"]]
    networks = operator_call(["ec2", "describe-subnets", "--subnet-ids", *subnets])["Subnets"]
    return {
        "address": found["Endpoint"]["Address"],
        "secret": found["MasterUserSecret"]["SecretArn"],
        # It may move within these networks, so its present address there says nothing.
        "networks": sorted(row["CidrBlock"] for row in networks),
    }


def administrator_password(secret):
    """Read it from AWS and tell nobody. The usual way would keep the answer in a private log."""
    select_profile(ROOT)
    answer = signed_in_run(
        ["aws", "secretsmanager", "get-secret-value", "--secret-id", secret, "--query", "SecretString"]
        + ["--region", "us-east-1", "--output", "text", "--no-cli-pager"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if answer.returncode:
        raise NoAnswer("the_password_of_the_administrator_could_not_be_read")
    return json.loads(answer.stdout)["password"]


def way_out(networks):
    """Names, and PostgreSQL in the networks of the databases. A rule cannot name one single database."""
    return [
        internet()[0],
        {"to": [{"ipBlock": {"cidr": cidr}} for cidr in networks], "ports": [port(access.PORT)]},
    ]


def relay(name, address):
    return own(
        {
            "apiVersion": "v1",
            "kind": "Pod",
            "metadata": {"name": name, "namespace": APPS, "labels": {"idp.local/database-relay": name}},
            "spec": {
                "automountServiceAccountToken": False,
                "enableServiceLinks": False,
                "restartPolicy": "Never",
                # Also a relay that nobody removes comes to an end.
                "activeDeadlineSeconds": 900,
                "terminationGracePeriodSeconds": 1,
                "securityContext": {
                    "runAsNonRoot": True,
                    "runAsUser": 10001,
                    "runAsGroup": 10001,
                    "seccompProfile": {"type": "RuntimeDefault"},
                },
                "containers": [
                    {
                        "name": "relay",
                        "image": image(),
                        "command": ["python", "-c", RELAY, address, str(access.PORT), str(access.PORT)],
                        "securityContext": {
                            "allowPrivilegeEscalation": False,
                            "readOnlyRootFilesystem": True,
                            "capabilities": {"drop": ["ALL"]},
                        },
                        "resources": {
                            "requests": {"cpu": "10m", "memory": "24Mi"},
                            "limits": {"cpu": "200m", "memory": "64Mi"},
                        },
                    }
                ],
            },
        }
    )


@contextlib.contextmanager
def forwarded(pod):
    """A port on this machine that leads into the Pod."""
    # The usual limit for a request would end this one while it is still needed.
    prefix = [part for part in PREFIX if not part.startswith("--request-timeout=")]
    process = subprocess.Popen(
        prefix + ["-n", APPS, "port-forward", "pod/" + pod, f":{access.PORT}", "--address", "127.0.0.1"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    late = threading.Timer(30, process.kill)
    late.start()
    try:
        # The first line names the port that was free. Without it, kubectl has given up or takes too long.
        found = re.match(r"Forwarding from 127\.0\.0\.1:(\d+)", process.stdout.readline())
        late.cancel()
        if not found:
            raise NoAnswer("the_way_into_the_cluster_did_not_open")
        yield int(found[1])
    finally:
        late.cancel()
        process.terminate()
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(timeout=5)
        process.kill()


@contextlib.contextmanager
def way(address, networks):
    """The relay with its network rule, and both are gone afterwards."""
    name = "database-relay-" + uuid4().hex[:12]
    rule = policy(name, APPS, {"idp.local/database-relay": name}, egress=way_out(networks))
    try:
        apply(rule)
        apply(relay(name, address))
        waited = kube(
            ["wait", "--for=condition=Ready", "pod/" + name, "-n", APPS, f"--timeout={SECONDS}s"],
            name="database-relay",
            timeout=SECONDS + 10,
            check=False,
        )
        if waited.returncode:
            raise NoAnswer("the_relay_did_not_start_in_the_cluster")
        with forwarded(name) as local:
            yield local
    finally:
        for kind in ("pod", "networkpolicy"):
            kube(
                ["delete", kind, name, "-n", APPS, "--ignore-not-found", "--wait=false"],
                name="database-relay-end",
                check=False,
            )


def signed_in(local, address, user, password, *, seconds=30, wait=time.sleep):
    """A connection that ends at this database and nowhere else, whoever stands in between."""
    end = time.monotonic() + seconds
    while True:
        try:
            return psycopg.connect(
                host=address,
                hostaddr="127.0.0.1",
                port=local,
                user=user,
                password=password,
                dbname=user,
                sslmode="verify-full",
                sslrootcert=str(CERTIFICATES),
                connect_timeout=10,
                autocommit=True,
            )
        except psycopg.OperationalError as error:
            # A network rule needs a few seconds until every machine knows it.
            if time.monotonic() > end:
                raise NoAnswer("the_database_did_not_answer") from error
            wait(2)


def secret(service_id, operation_id, values):
    """What the app gets to read: its variables, and the file with the certificates."""
    values = values | {access.CERTIFICATES: CERTIFICATES.read_text()}
    return own(
        {
            "apiVersion": "v1",
            "kind": "Secret",
            "metadata": {
                "name": access.secret_name(operation_id),
                "namespace": APPS,
                "labels": {"idp.local/service-id": str(UUID(str(service_id)))},
            },
            "type": "Opaque",
            "data": {key: base64.b64encode(value.encode()).decode() for key, value in values.items()},
        }
    )


def rule_name(service_id):
    return "database-" + UUID(str(service_id)).hex


def rule(service_id, networks):
    """The way of this one app to the databases. Its other rules stay as they are, and this one is added."""
    sid = str(UUID(str(service_id)))
    made = policy(rule_name(sid), APPS, {"idp.local/service-id": sid}, egress=way_out(networks))
    made["metadata"]["labels"]["idp.local/service-id"] = sid
    return made


def connect(service_id, operation_id, database_id):
    """Give the app its user, its database and the way there. Doing it again gives it a new password.

    The new user signs in once, from where the app will be. Only what worked then gets into the cluster.
    """
    place = server(database_id)
    if place is None:
        raise NoAnswer("the_database_does_not_exist_any_more")
    user, password = access.user_of(service_id), access.new_password()
    with way(place["address"], place["networks"]) as local:
        master = administrator_password(place["secret"])
        with signed_in(local, place["address"], access.ADMINISTRATOR, master) as connection:
            access.open_user(connection, user, password)
        with signed_in(local, place["address"], user, password) as connection:
            if not access.works(connection, user):
                raise RuntimeError("the_new_user_cannot_work_with_its_database")
    for value in (
        rule(service_id, place["networks"]),
        secret(service_id, operation_id, access.settings(place["address"], user, password)),
    ):
        ensure_owned(value)
        apply(value)


def remove(kind, name):
    kube(["delete", kind, name, "-n", APPS, "--ignore-not-found"], name="database-end")


def lock(service_id, database_id):
    """End the user of this app. A database that is gone took all of its users with it."""
    place = server(database_id)
    if place is None:
        return
    with way(place["address"], place["networks"]) as local:
        master = administrator_password(place["secret"])
        with signed_in(local, place["address"], access.ADMINISTRATOR, master) as connection:
            access.lock_user(connection, access.user_of(service_id))
