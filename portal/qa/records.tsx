import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, ApiError } from "../src/api";
import { demoOperations } from "../src/fixtures";
import type { Operation } from "../src/domain";
import type { OperationPage } from "../src/history";
import {
  useOperationArtifacts,
  useOperationEvents,
  useOperationEvidence,
  useServiceHistory,
} from "../src/useOperationRecords";

type Kind = "evidence" | "events" | "artifacts" | "history";
type Read = {
  kind: Kind;
  id: string;
  before?: number;
  signal: AbortSignal;
  resolve: (value: unknown) => void;
  reject: (error: Error) => void;
};
function fakeTransport() {
  const reads: Read[] = [];
  function read<T>(
    kind: Kind,
    id: string,
    signal: AbortSignal,
    before?: number,
  ) {
    return new Promise<T>((resolve, reject) =>
      reads.push({
        kind,
        id,
        before,
        signal,
        resolve: (value) => resolve(value as T),
        reject,
      }),
    );
  }
  const client: typeof api = {
    ...api,
    evidence: (operation, signal) => read("evidence", operation.id, signal),
    events: (operation, signal) => read("events", operation.id, signal),
    artifacts: (operation, signal) => read("artifacts", operation.id, signal),
    history: (id, signal, before) => read("history", id, signal, before),
  };
  return { reads, client };
}
const a: Operation = { ...demoOperations[0], generation: 3 },
  b = demoOperations[1];
const historyPage = (
  operation: Operation,
  time = "2026-10-22T00:00:00Z",
  cursor: number | null = 3,
): OperationPage => ({
  service_id: operation.service_id,
  items: [operation],
  next_before_generation: cursor,
  observed_at: time,
  coverage: "operation_snapshots",
});
const response = (operation: Operation) => ({
  operation_id: operation.id,
  service_id: operation.service_id,
  generation: operation.generation,
  records: [],
  events: [],
  reports: [],
});
type Config = {
  kind: Kind;
  operation: Operation;
  active: boolean;
  client: typeof api;
};
type State = {
  value: { operation_id?: string } | OperationPage | null;
  error: string;
  loading: boolean;
  older: () => Promise<void>;
  refresh: () => void;
};
function Probe({
  config,
  report,
}: {
  config: Config;
  report: (state: State) => void;
}) {
  const evidence = useOperationEvidence(
    config.operation,
    config.active && config.kind === "evidence",
    config.client,
  );
  const events = useOperationEvents(
    config.operation,
    config.active && config.kind === "events",
    config.client,
  );
  const artifacts = useOperationArtifacts(
    config.operation,
    config.active && config.kind === "artifacts",
    config.client,
  );
  const history = useServiceHistory(
    config.operation.service_id,
    config.active && config.kind === "history",
    config.client,
  );
  const selected =
    config.kind === "history"
      ? { value: history.page, ...history }
      : {
          ...{ evidence, events, artifacts }[config.kind],
          older: history.older,
          refresh: history.refresh,
        };
  useEffect(
    () => report(selected),
    [selected.value, selected.error, selected.loading],
  );
  return (
    <pre aria-label="Latest hook snapshot">
      {JSON.stringify(
        {
          value: selected.value,
          error: selected.error,
          loading: selected.loading,
        },
        null,
        2,
      )}
    </pre>
  );
}
const frame = () =>
  new Promise<void>((resolve) =>
    requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
  );
function Harness() {
  const [config, setConfig] = useState<Config | null>(null),
    [results, setResults] = useState<
      { name: string; passed: boolean; detail?: string }[]
    >([]),
    [running, setRunning] = useState(false),
    [status, setStatus] = useState("Not run");
  const state = useRef<State | null>(null);
  const report = (value: State) => {
    state.current = value;
  };
  async function run() {
    setRunning(true);
    setResults([]);
    setStatus("Running production hooks with simulated transport");
    const check = async (name: string, test: () => Promise<boolean>) => {
      try {
        const passed = await test();
        setResults((rows) => [...rows, { name, passed }]);
      } catch (error) {
        setResults((rows) => [
          ...rows,
          {
            name,
            passed: false,
            detail: error instanceof Error ? error.message : "Scenario failed",
          },
        ]);
      }
    };
    async function mount(kind: Kind, operation = a) {
      setConfig(null);
      await frame();
      const transport = fakeTransport();
      setConfig({ kind, operation, active: true, client: transport.client });
      await frame();
      if (transport.reads.length !== 1)
        throw Error("Expected one controlled read");
      return transport;
    }
    const selectedId = () =>
      (state.current?.value as { operation_id?: string } | null)?.operation_id;
    const page = () => state.current?.value as OperationPage | null;
    for (const kind of ["evidence", "events", "artifacts"] as const) {
      await check(
        `${kind}: late success cannot replace the next operation`,
        async () => {
          const t = await mount(kind);
          setConfig({ kind, operation: b, active: true, client: t.client });
          await frame();
          t.reads[1].resolve(response(b));
          await frame();
          t.reads[0].resolve(response(a));
          await frame();
          return (
            t.reads[0].signal.aborted &&
            selectedId() === b.id &&
            state.current?.error === ""
          );
        },
      );
      await check(
        `${kind}: late rejection cannot overwrite next-operation success`,
        async () => {
          const t = await mount(kind);
          setConfig({ kind, operation: b, active: true, client: t.client });
          await frame();
          t.reads[1].resolve(response(b));
          await frame();
          t.reads[0].reject(Error("Simulated late rejection"));
          await frame();
          return (
            selectedId() === b.id &&
            state.current?.error === "" &&
            !state.current.loading
          );
        },
      );
      await check(
        `${kind}: deactivation clears and rejects an in-flight result`,
        async () => {
          const t = await mount(kind);
          setConfig({ kind, operation: a, active: false, client: t.client });
          await frame();
          t.reads[0].resolve(response(a));
          await frame();
          return (
            t.reads[0].signal.aborted &&
            state.current?.value === null &&
            state.current.error === "" &&
            !state.current.loading
          );
        },
      );
      await check(
        `${kind}: current failure stays unavailable and stops loading`,
        async () => {
          const t = await mount(kind);
          t.reads[0].reject(Error("Simulated current read failure"));
          await frame();
          return (
            state.current?.value === null &&
            !!state.current.error &&
            !state.current.loading
          );
        },
      );
    }
    await check(
      "history: failed same-service refresh retains rows and original read time",
      async () => {
        const t = await mount("history");
        t.reads[0].resolve(historyPage(a));
        await frame();
        state.current!.refresh();
        await frame();
        t.reads[1].reject(Error("Simulated history refresh failure"));
        await frame();
        return (
          page()?.items[0]?.id === a.id &&
          page()?.observed_at === "2026-10-22T00:00:00Z" &&
          !!state.current?.error &&
          !state.current.loading
        );
      },
    );
    await check(
      "history: late older page cannot enter the next service",
      async () => {
        const t = await mount("history");
        t.reads[0].resolve(historyPage(a));
        await frame();
        const older = state.current!.older();
        await frame();
        setConfig({
          kind: "history",
          operation: b,
          active: true,
          client: t.client,
        });
        await frame();
        t.reads[2].resolve(historyPage(b, undefined, null));
        await frame();
        t.reads[1].resolve(
          historyPage({ ...a, id: "older-a", generation: 2 }, undefined, 2),
        );
        await older;
        await frame();
        return (
          t.reads[1].signal.aborted &&
          page()?.service_id === b.service_id &&
          page()?.items.length === 1
        );
      },
    );
    await check(
      "history: deactivation cancels refresh and hides retained rows",
      async () => {
        const t = await mount("history");
        t.reads[0].resolve(historyPage(a));
        await frame();
        state.current!.refresh();
        await frame();
        setConfig({
          kind: "history",
          operation: a,
          active: false,
          client: t.client,
        });
        await frame();
        t.reads[1].resolve(historyPage(a));
        await frame();
        return (
          t.reads[1].signal.aborted && page() === null && !state.current?.error
        );
      },
    );
    await check(
      "history: duplicate older clicks make one read and append once",
      async () => {
        const t = await mount("history");
        t.reads[0].resolve(historyPage(a));
        await frame();
        const first = state.current!.older(),
          second = state.current!.older();
        await frame();
        if (t.reads.length !== 2) return false;
        t.reads[1].resolve(
          historyPage({ ...a, id: "older-a", generation: 2 }, undefined, 2),
        );
        await Promise.all([first, second]);
        await frame();
        return (
          page()
            ?.items.map((o) => o.generation)
            .join(",") === "3,2"
        );
      },
    );
    await check(
      "history: successful refresh replaces the window and its read time",
      async () => {
        const t = await mount("history");
        t.reads[0].resolve(historyPage(a));
        await frame();
        state.current!.refresh();
        await frame();
        t.reads[1].resolve(historyPage(a, "2026-10-22T01:00:00Z", null));
        await frame();
        return (
          page()?.items.length === 1 &&
          page()?.observed_at === "2026-10-22T01:00:00Z" &&
          !state.current?.error
        );
      },
    );
    await check(
      "history: a different client cannot inherit retained same-ID rows",
      async () => {
        const t = await mount("history");
        t.reads[0].resolve(historyPage(a));
        await frame();
        const next = fakeTransport();
        setConfig({
          kind: "history",
          operation: a,
          active: true,
          client: next.client,
        });
        await frame();
        next.reads[0].reject(Error("Simulated next-client failure"));
        await frame();
        return page() === null && !!state.current?.error;
      },
    );
    for (const status of [401, 403, 404]) {
      await check(
        `history: explicit ${status} refresh response withdraws cached rows`,
        async () => {
          const t = await mount("history");
          t.reads[0].resolve(historyPage(a));
          await frame();
          state.current!.refresh();
          await frame();
          t.reads[1].reject(
            new ApiError(status, "Simulated denied history read"),
          );
          await frame();
          return (
            page() === null && !!state.current?.error && !state.current.loading
          );
        },
      );
    }
    await check(
      "history: explicit denial during pagination withdraws cached rows",
      async () => {
        const t = await mount("history");
        t.reads[0].resolve(historyPage(a));
        await frame();
        const older = state.current!.older();
        await frame();
        t.reads[1].reject(
          new ApiError(404, "Simulated unavailable history scope"),
        );
        await older;
        await frame();
        return (
          page() === null && !!state.current?.error && !state.current.loading
        );
      },
    );
    for (const kind of [
      "evidence",
      "events",
      "artifacts",
      "history",
    ] as const) {
      await check(`${kind}: unmount aborts its pending read`, async () => {
        const t = await mount(kind);
        setConfig(null);
        await frame();
        return t.reads[0].signal.aborted;
      });
    }
    setConfig(null);
    await frame();
    setRunning(false);
    setStatus("Complete: simulated transport, actual React hook lifecycle");
  }
  return (
    <main>
      <h1>Portal record-hook checks</h1>
      <p>
        This isolated harness runs production React hooks against controlled
        promises. It has no API proxy, identity session, database or cloud
        connection. It simulates transport failures and delayed responses; it
        does not prove a real outage, permission denial or token expiry.
      </p>
      <button onClick={run} disabled={running}>
        Run read checks
      </button>
      <p role="status">{status}</p>
      <p>
        {results.filter((row) => row.passed).length} passed / {results.length}{" "}
        scenarios
      </p>
      <ol>
        {results.map((row) => (
          <li key={row.name}>
            <strong>{row.passed ? "PASS" : "FAIL"}</strong> {row.name}
            {row.detail && <p>{row.detail}</p>}
          </li>
        ))}
      </ol>
      {config && <Probe config={config} report={report} />}
    </main>
  );
}
const style = document.createElement("style");
style.textContent =
  "body{font:16px system-ui;background:#10131a;color:#e8eaf0;margin:0}main{max-width:1000px;margin:auto;padding:28px}p{line-height:1.6}button{padding:12px;border-radius:8px;cursor:pointer}li{margin:12px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere}strong{color:#bcb1ff}";
document.head.append(style);
createRoot(document.getElementById("root")!).render(<Harness />);
