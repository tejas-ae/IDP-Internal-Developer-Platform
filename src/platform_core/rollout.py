"""What became of a new version in the cluster. If it is taken back, its developer reads why."""

import re

from platform_core.own_app import PORT


class NotHealthy(RuntimeError):
    """The cluster started the new version, and it did not become healthy in time. Nothing else was wrong.

    Only this leads back to the version from before. A cluster that cannot be read says nothing about it.
    """


def gave_up(deployment):
    """Whether Kubernetes has stopped waiting for the version that the deployment asks for right now."""
    status = deployment.get("status", {})
    return status.get("observedGeneration") == deployment["metadata"]["generation"] and any(
        row["type"] == "Progressing" and row.get("reason") == "ProgressDeadlineExceeded"
        for row in status.get("conditions", [])
    )


def why(pods, told, path, memory, outside=False):
    """One sentence for the developer. The Pods say how a container ended, the events what its checks got.

    `outside` says that the cluster was content, and only the public address did not answer.
    """
    states = [
        state
        for pod in pods
        for container in pod.get("status", {}).get("containerStatuses", [])
        for state in (container.get("state", {}), container.get("lastState", {}))
    ]
    ended = [state["terminated"] for state in states if "terminated" in state]
    waiting = {state["waiting"].get("reason") for state in states if "waiting" in state}
    told = " ".join(told)
    if any(row.get("reason") == "OOMKilled" for row in ended):
        return f"It needed more than its {memory} MB of memory."
    if answer := re.search(r"statuscode: (\d{3})", told):
        return f"GET {path} answered {answer[1]} in the cluster. It has to answer 200."
    # With these two codes a container ends that Kubernetes stopped, because it had failed its checks.
    if crashed := [row["exitCode"] for row in ended if row.get("exitCode") not in {None, 0, 137, 143}]:
        return f"It ended by itself with exit code {crashed[-1]}."
    if waiting & {"ErrImagePull", "ImagePullBackOff"}:
        return "The cluster could not load its image."
    if "Insufficient" in told:
        return "There was not enough room for it in the cluster."
    if "connection refused" in told:
        return f"Nothing answered on port {PORT}."
    if "deadline exceeded" in told or "Client.Timeout" in told:
        return f"GET {path} did not answer within 3 seconds."
    if outside:
        return "It runs in the cluster, but its public address did not answer."
    return "It did not become healthy in time."
