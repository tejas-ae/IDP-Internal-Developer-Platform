from copy import deepcopy

import pytest

from platform_core.cloud_bootstrap import budget_alerts, validate_budget


def budget():
    return {
        "BudgetType": "COST",
        "TimeUnit": "DAILY",
        "BudgetLimit": {"Amount": "8.0", "Unit": "USD"},
        "Metrics": ["UnblendedCost"],
        "FilterExpression": {"Not": {"Dimensions": {"Key": "RECORD_TYPE", "Values": ["Credit", "Refund"]}}},
    }


def test_console_format_and_legacy_format_both_preserve_gross_cost():
    modern = budget()
    assert validate_budget(modern) == "FilterExpression/Metrics"
    legacy = {key: value for key, value in modern.items() if key not in {"Metrics", "FilterExpression"}}
    legacy["CostTypes"] = {"IncludeCredit": False, "IncludeRefund": False}
    assert validate_budget(legacy) == "CostTypes/CostFilters"


@pytest.mark.parametrize(
    "change",
    [
        {"Metrics": ["NetUnblendedCost"]},
        {"Metrics": ["AmortizedCost"]},
        {"FilterExpression": {}},
        {"FilterExpression": {"Not": {"Dimensions": {"Key": "RECORD_TYPE", "Values": ["Credit"]}}}},
        {"FilterExpression": {"Dimensions": {"Key": "SERVICE", "Values": ["Amazon EC2"]}}},
        {"TimeUnit": "MONTHLY"},
        {"BudgetLimit": {"Amount": "9", "Unit": "USD"}},
        {"BudgetLimit": {"Amount": "8", "Unit": "EUR"}},
        {"CostTypes": {"IncludeCredit": True, "IncludeRefund": False}},
        {"BillingViewArn": "a-filtered-billing-view"},
    ],
)
def test_changed_cost_basis_or_scope_is_rejected(change):
    observed = budget() | change
    with pytest.raises(ValueError):
        validate_budget(observed)


def test_additional_filter_cannot_hide_unrelated_account_spend():
    observed = budget()
    observed["FilterExpression"]["And"] = [{"Dimensions": {"Key": "REGION", "Values": ["us-east-1"]}}]
    with pytest.raises(ValueError):
        validate_budget(observed)


def primary_view():
    return {
        "arn": "arn:aws:billing::111122223333:billingview/primary",
        "billingViewType": "PRIMARY",
        "ownerAccountId": "111122223333",
        "healthStatus": {"statusCode": "HEALTHY"},
    }


def test_primary_view_returned_by_console_is_validated_instead_of_rejected():
    view = primary_view()
    observed = budget() | {"BillingViewArn": view["arn"]}
    assert validate_budget(observed, billing_view=view, account="111122223333") == "FilterExpression/Metrics"


@pytest.mark.parametrize(
    "change",
    [
        {"billingViewType": "CUSTOM"},
        {"ownerAccountId": "444455556666"},
        {"arn": "arn:aws:billing::111122223333:billingview/another-view"},
        {"healthStatus": {"statusCode": "UNHEALTHY"}},
    ],
)
def test_narrower_foreign_or_unhealthy_view_is_rejected(change):
    view = primary_view()
    observed = budget() | {"BillingViewArn": view["arn"]}
    with pytest.raises(ValueError):
        validate_budget(observed, billing_view=view | change, account="111122223333")


@pytest.mark.parametrize(
    "legacy",
    [
        {},
        {"IncludeCredit": False},
        {
            "IncludeCredit": False,
            "IncludeRefund": False,
            "IncludeTax": False,
        },
    ],
)
def test_missing_or_narrowed_legacy_charge_types_fail_closed(legacy):
    observed = {key: value for key, value in budget().items() if key not in {"Metrics", "FilterExpression"}}
    observed["CostTypes"] = legacy
    with pytest.raises(ValueError):
        validate_budget(observed)


@pytest.mark.parametrize(
    "fault", [None, "implicit_percentage", "forecast", "duplicate", "missing_recipient", "pagination"]
)
def test_alert_check_does_not_publish_recipient_or_claim_delivery(monkeypatch, fault):
    notifications = [
        {
            "NotificationType": "ACTUAL",
            "ComparisonOperator": "GREATER_THAN",
            "Threshold": t,
            "ThresholdType": "PERCENTAGE",
        }
        for t in (50, 80, 100)
    ]
    if fault == "forecast":
        notifications[0]["NotificationType"] = "FORECASTED"
    if fault == "duplicate":
        notifications[0]["Threshold"] = 80
    if fault == "implicit_percentage":
        for notification in notifications:
            notification.pop("ThresholdType")

    def fake_aws(args, *, name):
        if args[1] == "describe-notifications-for-budget":
            return {"Notifications": deepcopy(notifications)}
        response = {
            "Subscribers": []
            if fault == "missing_recipient"
            else [
                {"SubscriptionType": "EMAIL", "Address": "private-recipient@example.invalid"},
            ]
        }
        if fault == "pagination":
            response["NextToken"] = "unread-page"
        return response

    monkeypatch.setattr("platform_core.cloud_bootstrap.aws", fake_aws)
    if fault == "pagination":
        with pytest.raises(RuntimeError, match="incomplete"):
            budget_alerts("111122223333", "example")
        return
    report = budget_alerts("111122223333", "example")
    assert report["alert_configuration_verified"] is (fault in (None, "implicit_percentage"))
    assert report["email_confirmation_verified"] is False
    assert report["alert_delivery_verified"] is False
    assert "private-recipient" not in str(report)
