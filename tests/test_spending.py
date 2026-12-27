"""What a service costs while it exists: its price, since when, and until when."""

from uuid import uuid4

import pytest
from conftest import OUTSIDER, READER
from psycopg.types.json import Jsonb
from test_template_requests import (  # noqa: F401
    ABSENT,
    OTHER_PLAN,
    PLAN,
    SOURCE,
    TEMPLATE,
    VERIFIED,
    ask,
    call,
    owner,
)

pytestmark = pytest.mark.integration
DATABASE = {"size": "db.t4g.small", "storage_gb": 100}


def costs(client, headers, service):
    answer = client.get("/v1/spending", headers=headers)
    assert answer.status_code == 200
    return next((row for row in answer.json()["items"] if row["service_id"] == service), None)


def moment(owner, what, operation):  # noqa: F811
    query = {
        "began": "SELECT delivered_at FROM catalog.outbox WHERE operation_id=%s",
        "ended": "SELECT finished_at FROM catalog.operations WHERE id=%s",
    }[what]
    return owner.execute(query, (operation,)).fetchone()[0].isoformat()


def test_it_counts_from_the_start_of_the_work_until_the_removal_is_proven(client, headers, owner):  # noqa: F811
    accepted = ask(client, headers, template="postgres-database", inputs=DATABASE).json()
    service, operation = accepted["service_id"], accepted["operation_id"]
    # As long as nobody has started it, there is nothing to pay.
    assert costs(client, headers, service) is None
    call(owner, "begin_terraform", operation, TEMPLATE, PLAN, SOURCE)
    row = costs(client, headers, service)
    # The size and every GB have a price. The settings themselves are not part of the answer.
    assert row["monthly"] == 34.86
    assert row.keys() == {"service_id", "team", "name", "template", "since", "until", "monthly"}
    owner.execute("SET timezone='UTC'")
    assert (row["since"], row["until"]) == (moment(owner, "began", operation), None)

    call(owner, "finish_terraform", operation, PLAN, Jsonb(VERIFIED))
    key = headers | {"Idempotency-Key": uuid4().hex}
    removal = client.delete(f"/v1/services/{service}?expected_generation=1", headers=key).json()
    call(owner, "begin_terraform", removal["operation_id"], TEMPLATE, OTHER_PLAN, SOURCE)
    # A removal that is not finished has not saved anything yet.
    assert costs(client, headers, service)["until"] is None
    call(owner, "finish_terraform", removal["operation_id"], OTHER_PLAN, Jsonb(ABSENT))
    ended = moment(owner, "ended", removal["operation_id"])
    assert costs(client, headers, service) == row | {"until": ended}


@pytest.mark.parametrize(
    ("workflow", "price"), [("AwsServiceRequestWorkflowV1", 24), ("ServiceRequestWorkflowV1", None)]
)
def test_only_what_ran_on_aws_costs_something(client, headers, owner, workflow, price):  # noqa: F811
    accepted = ask(client, headers, template="python-http").json()
    owner.execute(
        "UPDATE catalog.outbox SET workflow_type=%s,attempts=1,delivered_at=clock_timestamp() "
        "WHERE operation_id=%s",
        (workflow, accepted["operation_id"]),
    )
    row = costs(client, headers, accepted["service_id"])
    assert (row and row["monthly"]) == price


def test_a_kind_that_is_paid_by_use_has_no_price_of_its_own(client, headers, owner):  # noqa: F811
    accepted = ask(client, headers, template="storage-bucket").json()
    call(owner, "begin_terraform", accepted["operation_id"], TEMPLATE, PLAN, SOURCE)
    assert costs(client, headers, accepted["service_id"])["monthly"] == 0


def test_a_kind_that_this_version_does_not_know_has_no_price_at_all(client, headers, owner):  # noqa: F811
    accepted = ask(client, headers).json()
    call(owner, "begin_terraform", accepted["operation_id"], TEMPLATE, PLAN, SOURCE)

    def rename(template):
        change = "UPDATE catalog.services SET template=%s WHERE id=%s"
        owner.execute(change, (template, accepted["service_id"]))

    rename("message-board")
    try:
        assert costs(client, headers, accepted["service_id"])["monthly"] is None
    finally:
        # The other tests share this catalog, and the operator's program refuses to guess a price.
        rename("virtual-machine")


def test_only_the_own_team_sees_it(client, headers, token, owner):  # noqa: F811
    accepted = ask(client, headers).json()
    call(owner, "begin_terraform", accepted["operation_id"], TEMPLATE, PLAN, SOURCE)

    def seen_by(**claims):
        return costs(client, {"Authorization": f"Bearer {token(**claims)}"}, accepted["service_id"])

    assert seen_by(sub=READER)["monthly"] == 13.86
    assert seen_by(sub=OUTSIDER) is None
    assert client.get("/v1/spending").status_code == 401
    write_only = {"Authorization": f"Bearer {token(scope='platform:write')}"}
    assert client.get("/v1/spending", headers=write_only).status_code == 403
