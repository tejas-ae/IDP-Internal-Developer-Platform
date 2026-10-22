import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";
import type { Operation } from "./domain";
import { appendHistory } from "./history";
import type { OperationEvidence, OperationPage } from "./history";
import type { WorkflowEvents } from "./workflowEvents";
import type { ArtifactView } from "./reportArtifacts";

export function useOperationArtifacts(
  operation: Operation | null,
  active: boolean,
  client: typeof api = api,
) {
  const [value, setValue] = useState<ArtifactView | null>(null),
    [error, setError] = useState(""),
    [loading, setLoading] = useState(false);
  const id = operation?.id,
    state = operation?.state,
    run = operation?.workflow_run_id;
  useEffect(() => {
    setValue(null);
    setError("");
    setLoading(false);
    if (!active || !operation) return;
    const controller = new AbortController();
    setLoading(true);
    client
      .artifacts(operation, controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) setValue(result);
      })
      .catch(() => {
        if (!controller.signal.aborted)
          setError("Reviewed reports unavailable.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [id, state, run, active, client]);
  return {
    value: active && value?.operation_id === id ? value : null,
    error: active ? error : "",
    loading: active && loading,
  };
}

export function useOperationEvents(
  operation: Operation | null,
  active: boolean,
  client: typeof api = api,
) {
  const [value, setValue] = useState<WorkflowEvents | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const id = operation?.id,
    state = operation?.state,
    run = operation?.workflow_run_id;
  useEffect(() => {
    setValue(null);
    setError("");
    setLoading(false);
    if (!active || !operation) return;
    const controller = new AbortController();
    setLoading(true);
    client
      .events(operation, controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) setValue(result);
      })
      .catch((e) => {
        if (!controller.signal.aborted)
          setError(
            e instanceof Error ? e.message : "Workflow history unavailable.",
          );
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [id, state, run, active, client]);
  return {
    value: active && value?.operation_id === id ? value : null,
    error: active ? error : "",
    loading: active && loading,
  };
}

export function useServiceHistory(
  serviceId: string | undefined,
  active: boolean,
  client: typeof api = api,
) {
  const [page, setPage] = useState<OperationPage | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [revision, setRevision] = useState(0);
  const controller = useRef<AbortController | null>(null);
  const pending = useRef(false);
  const scope = useRef<{
    serviceId: string | undefined;
    active: boolean;
    client: typeof api;
  } | null>(null);
  const matchingScope =
    scope.current?.serviceId === serviceId &&
    scope.current?.active === active &&
    scope.current?.client === client;
  useEffect(() => {
    controller.current?.abort();
    const keepLoadedPage =
      active &&
      scope.current?.active &&
      scope.current.serviceId === serviceId &&
      scope.current.client === client;
    scope.current = { serviceId, active, client };
    if (!keepLoadedPage) setPage(null);
    setError("");
    pending.current = false;
    setLoading(false);
    if (!active || !serviceId) return;
    const request = new AbortController();
    controller.current = request;
    pending.current = true;
    setLoading(true);
    client
      .history(serviceId, request.signal)
      .then((value) => {
        if (!request.signal.aborted) setPage(value);
      })
      .catch((e) => {
        if (!request.signal.aborted) {
          if (e instanceof ApiError && [401, 403, 404].includes(e.status))
            setPage(null);
          setError(e instanceof Error ? e.message : "History unavailable.");
        }
      })
      .finally(() => {
        if (!request.signal.aborted) {
          pending.current = false;
          setLoading(false);
        }
      });
    return () => request.abort();
  }, [serviceId, active, revision, client]);

  async function older() {
    if (
      !active ||
      !matchingScope ||
      !serviceId ||
      !page ||
      page.service_id !== serviceId ||
      page.next_before_generation === null ||
      page.items.length >= 200 ||
      pending.current
    )
      return;
    const request = new AbortController();
    controller.current = request;
    pending.current = true;
    setLoading(true);
    setError("");
    try {
      const next = await client.history(
        serviceId,
        request.signal,
        page.next_before_generation,
      );
      if (!request.signal.aborted) setPage(appendHistory(page, next));
    } catch (e) {
      if (!request.signal.aborted) {
        if (e instanceof ApiError && [401, 403, 404].includes(e.status))
          setPage(null);
        setError(e instanceof Error ? e.message : "Older history unavailable.");
      }
    } finally {
      if (!request.signal.aborted) {
        pending.current = false;
        setLoading(false);
      }
    }
  }
  // The cleanup must also cancel a later pagination request, not just the initial page.
  useEffect(
    () => () => controller.current?.abort(),
    [serviceId, active, revision, client],
  );
  return {
    page:
      active && matchingScope && page?.service_id === serviceId ? page : null,
    error: active && matchingScope ? error : "",
    loading: active && matchingScope && loading,
    older,
    refresh: () => {
      controller.current?.abort();
      setRevision((r) => r + 1);
    },
  };
}

export function useOperationEvidence(
  operation: Operation | null,
  active: boolean,
  client: typeof api = api,
) {
  const [value, setValue] = useState<OperationEvidence | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const id = operation?.id,
    state = operation?.state,
    finished = operation?.finished_at;
  useEffect(() => {
    setValue(null);
    setError("");
    setLoading(false);
    if (!active || !operation) return;
    const request = new AbortController();
    setLoading(true);
    client
      .evidence(operation, request.signal)
      .then((value) => {
        if (!request.signal.aborted) setValue(value);
      })
      .catch((e) => {
        if (!request.signal.aborted)
          setError(e instanceof Error ? e.message : "Evidence unavailable.");
      })
      .finally(() => {
        if (!request.signal.aborted) setLoading(false);
      });
    return () => request.abort();
  }, [id, state, finished, active, client]);
  return {
    value: active && value?.operation_id === id ? value : null,
    error: active ? error : "",
    loading: active && loading,
  };
}
