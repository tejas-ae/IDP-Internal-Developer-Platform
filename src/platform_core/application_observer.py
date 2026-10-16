"""A separate identity that can read one Application and cannot write it."""

import re
from uuid import UUID

from platform_core.cloud_delivery import CONTROL
from platform_core.local_manifests import service_name


def observer_objects(service_id, service_account):
    name = service_name(str(UUID(service_id)))
    if (
        not isinstance(service_account, str)
        or len(service_account) > 63
        or not re.fullmatch(r"idp-observe-[a-z0-9](?:[-a-z0-9]*[a-z0-9])?", service_account)
    ):
        raise ValueError("Use a separate operator-selected observer identity")
    role = "observer-" + name
    return [
        {
            "apiVersion": "v1",
            "kind": "ServiceAccount",
            "metadata": {"name": service_account, "namespace": CONTROL},
            "automountServiceAccountToken": False,
        },
        {
            "apiVersion": "rbac.authorization.k8s.io/v1",
            "kind": "Role",
            "metadata": {"name": role, "namespace": CONTROL},
            "rules": [
                {
                    "apiGroups": ["argoproj.io"],
                    "resources": ["applications"],
                    "resourceNames": [name],
                    "verbs": ["get"],
                }
            ],
        },
        {
            "apiVersion": "rbac.authorization.k8s.io/v1",
            "kind": "RoleBinding",
            "metadata": {"name": role, "namespace": CONTROL},
            "roleRef": {"apiGroup": "rbac.authorization.k8s.io", "kind": "Role", "name": role},
            "subjects": [{"kind": "ServiceAccount", "name": service_account, "namespace": CONTROL}],
        },
    ]
