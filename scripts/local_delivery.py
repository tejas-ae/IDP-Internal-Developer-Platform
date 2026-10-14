"""Operator entry point for the isolated local delivery environment."""

import argparse
import json
import subprocess
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from platform_core.local_delivery import (
    CONFIG,
    NAMESPACE,
    PRIVATE,
    WORKTREE,
    build_image,
    create_cluster,
    install_delivery,
    kubectl,
    publish,
    read,
    remove,
    service_name,
    wait_synced,
)


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("cluster")
    commands.add_parser("install")
    commands.add_parser("demo")
    for name in ["status", "fault", "recover", "delete"]:
        command = commands.add_parser(name)
        command.add_argument("service_id", type=UUID)
    deploy = commands.add_parser("deploy")
    deploy.add_argument("service_id", type=UUID)
    deploy.add_argument("--generation", type=int, default=1)
    deploy.add_argument("--version", default="1.0.0")
    forward = commands.add_parser("forward")
    forward.add_argument("service_id", type=UUID)
    forward.add_argument("--port", type=int, default=58081)
    args = parser.parse_args()
    if args.command == "cluster":
        create_cluster()
        print("Isolated project cluster is ready. Private configuration: .local/kubeconfig")
    elif args.command == "install":
        install_delivery()
        print("Namespace-scoped Argo CD and read-only local Git source are ready.")
    elif args.command == "deploy":
        image = build_image(args.version)
        revision = publish(
            args.service_id, args.generation, image["image"], "Deploy the local Python service"
        )
        print(json.dumps({**image, "source_revision": revision, "service_id": str(args.service_id)}))
    elif args.command == "demo":
        path = PRIVATE / "demo.json"
        if path.exists():
            saved = json.loads(path.read_text())
            service_id = UUID(saved["service_id"])
        else:
            service_id = uuid4()
        image = build_image("1.1.0")
        revision = publish(service_id, 1, image["image"], "Prepare the local delivery demonstration")
        wait_synced(service_id, revision)
        saved = {
            "service_id": str(service_id),
            "generation": 1,
            "source_revision": revision,
            **image,
            "owner": "Tejas Attarde",
            "purpose": "Manual local delivery screenshots",
            "review_after": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
            "next_action": "Capture proof, then delete this local demonstration with its operator command.",
        }
        path.write_text(json.dumps(saved, indent=2) + "\n")
        print(json.dumps(saved, indent=2))
    elif args.command == "status":
        name = service_name(args.service_id)
        app = read("application", name, "argocd").get("status", {})
        deployment = read("deployment", name, NAMESPACE)
        pods = json.loads(
            kubectl(
                "get",
                "pods",
                "-n",
                NAMESPACE,
                "-l",
                "idp.local/service-id=" + str(args.service_id),
                "-o",
                "json",
            ).stdout
        )["items"]
        print(
            json.dumps(
                {
                    "service_id": str(args.service_id),
                    "application": name,
                    "sync": app.get("sync"),
                    "health": app.get("health"),
                    "desired_replicas": deployment["spec"]["replicas"],
                    "ready_replicas": deployment.get("status", {}).get("readyReplicas", 0),
                    "pods": [
                        {
                            "name": p["metadata"]["name"],
                            "containers": [
                                {
                                    "ready": c["ready"],
                                    "image": c["image"],
                                    "waiting_reason": c.get("state", {}).get("waiting", {}).get("reason"),
                                }
                                for c in p.get("status", {}).get("containerStatuses", [])
                            ],
                        }
                        for p in pods
                    ],
                },
                indent=2,
            )
        )
    elif args.command == "fault":
        path = WORKTREE / "services" / str(args.service_id) / "deployment.json"
        deployment = json.loads(path.read_text())
        backup = PRIVATE / ("recovery-" + str(args.service_id) + ".json")
        previous = deployment["spec"]["template"]["spec"]["containers"][0]
        if not backup.exists():
            generation = int(next(e["value"] for e in previous["env"] if e["name"] == "SERVICE_GENERATION"))
            backup.write_text(json.dumps({"generation": generation, "image": previous["image"]}))
        saved = json.loads(backup.read_text())
        revision = publish(
            args.service_id,
            saved["generation"],
            "idp-python-http:" + "0" * 64,
            "Demonstrate an unavailable local image",
        )
        wait_synced(args.service_id, revision, health="Degraded", timeout=60)
        print("Failed update is visible. Capture its status before running recover.")
    elif args.command == "recover":
        backup = PRIVATE / ("recovery-" + str(args.service_id) + ".json")
        saved = json.loads(backup.read_text())
        revision = publish(
            args.service_id, saved["generation"], saved["image"], "Restore the previous working local image"
        )
        wait_synced(args.service_id, revision)
        backup.unlink()
        print("Healthy desired revision restored. Capture status and verify the endpoint.")
    elif args.command == "delete":
        revision = remove(args.service_id)
        print(
            json.dumps(
                {
                    "service_id": str(args.service_id),
                    "remaining_managed_resources": 0,
                    "cleanup_revision": revision,
                }
            )
        )
    else:
        if not 1 <= args.port <= 65535:
            raise ValueError("Invalid local forwarding port")
        subprocess.run(
            [
                "kubectl",
                "--kubeconfig",
                str(CONFIG),
                "--context",
                "kind-idp-local",
                "-n",
                NAMESPACE,
                "port-forward",
                "service/" + service_name(args.service_id),
                f"{args.port}:8080",
                "--address",
                "127.0.0.1",
            ],
            check=True,
        )


if __name__ == "__main__":
    main()
