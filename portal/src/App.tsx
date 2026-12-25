import { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  Check,
  CheckCircle2,
  Info,
  Layers3,
  Search,
  ShieldCheck,
} from "lucide-react";
import {
  apiFor,
  workspaces,
  clearPending,
  pendingFor,
  request,
  savePending,
} from "./api";
import type { PendingRequest, Workspace } from "./api";
import { mayWrite, requestTeam } from "./permissions";
import {
  accountLabel,
  authenticate,
  configured,
  identity,
  onSessionLost,
  signOut,
} from "./auth";
import {
  dateLabel,
  nodeFor,
  operationStatus,
  project,
  snapshotEvents,
  stages,
  validCommit,
  validName,
} from "./domain";
import type { JourneyEvent, Operation, Service, Status } from "./domain";
import { OperationHistory } from "./OperationHistory";
import { RecordedReplay } from "./RecordedReplay";
import { ServiceControlCenter } from "./ServiceControlCenter";
import { ObservedRequests } from "./ObservedRequests";
import { ArchitectureExplorer } from "./ArchitectureExplorer";
import { OperationComparison } from "./OperationComparison";
import { CommandPalette } from "./CommandPalette";
import { JourneyHero } from "./JourneyHero";
import { ServiceGrid } from "./ServiceGrid";
import { StepInspector } from "./StepInspector";
import { TopBar } from "./TopBar";
import { Badge, Modal, useMotion } from "./ui";
import { requestSentence, stageView } from "./summary";
import { StageCanvas } from "./scene/StageCanvas";
import type { Stage } from "./scene/stage";
import {
  linkedOperation,
  linkSteps,
  navigationCommands,
  parseViewLink,
  restoredViewLink,
  stepAvailable,
  viewLinkHash,
} from "./navigationModel";
import type { ParsedLink, ViewLink } from "./navigationModel";
import { loadedRequests, matchesRequest } from "./controlCenter";
import type { RequestFilter } from "./controlCenter";
import {
  useOperationEvents,
  useOperationArtifacts,
  useOperationEvidence,
  useServiceHistory,
} from "./useOperationRecords";
import {
  demoEvents,
  demoOperations,
  demoProjection,
  demoServices,
} from "./demo";

const repo = "https://github.com/tejas-ae/IDP-Internal-Developer-Platform";
const leads: Record<string, string> = {
  Overview: "From an idea to a service. See every handoff along the way.",
  Services: "Your team’s services, what was asked for and what was last seen.",
  Requests: "Every accepted request and how far it has come.",
  Activity: "Recorded facts, without filling in the gaps.",
  Architecture: "How the platform carries a request, and who may do what.",
  Documentation: "Run, understand and extend your platform.",
};
const guides = [
  [
    "Run the portal",
    "Local startup, browser client configuration and the API boundary.",
    "portal/README.md",
  ],
  [
    "Install on AWS",
    "Every command from an empty account to a second release.",
    "docs/AWS_INSTALL.md",
  ],
  [
    "Understand the platform",
    "Architecture, workflows and the maintained roadmap.",
    "docs/ROADMAP.md",
  ],
  [
    "Inspect the evidence",
    "Original reports, screenshots and their source bindings.",
    "evidence",
  ],
  [
    "Explore the portal plan",
    "Journey, timelines, replay and supported capabilities.",
    "docs/DEVELOPER_PORTAL.md",
  ],
];
function useMedia(text: string) {
  const [matches, setMatches] = useState(
    () => typeof matchMedia !== "undefined" && matchMedia(text).matches,
  );
  useEffect(() => {
    const query = matchMedia(text);
    const update = () => setMatches(query.matches);
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, [text]);
  return matches;
}

const pendingViewKey = "idp.portal.pending-view";
function initialNavigation(): ParsedLink {
  const direct = parseViewLink(location.hash);
  if (direct.kind !== "none") return direct;
  const query = new URLSearchParams(location.search);
  if (!query.has("state") || !query.has("code")) return direct;
  try {
    const raw = sessionStorage.getItem(pendingViewKey);
    sessionStorage.removeItem(pendingViewKey);
    if (!raw) return direct;
    const restored = restoredViewLink(raw, Date.now());
    if (restored) {
      history.replaceState(
        null,
        "",
        location.pathname + location.search + viewLinkHash(restored),
      );
      return { kind: "view", value: restored };
    }
  } catch {
    /* Invalid or unavailable session storage does not alter the destination. */
  }
  return direct;
}
export default function App() {
  const [navigation, setNavigation] = useState(() => ({
    link: initialNavigation(),
    revision: 0,
  }));
  const [workspace, setWorkspace] = useState<Workspace>(() =>
    navigation.link.kind === "view" ? navigation.link.value.workspace : "local",
  );
  useEffect(() => {
    const update = () => {
      if (location.hash === "#main") return;
      const link = parseViewLink(location.hash);
      setNavigation((current) => ({ link, revision: current.revision + 1 }));
      if (link.kind === "view") setWorkspace(link.value.workspace);
    };
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  return (
    <WorkspaceApp
      key={`${workspace}:${navigation.revision}`}
      workspace={workspace}
      initialLink={navigation.link}
      onWorkspaceChange={(next) => {
        history.replaceState(null, "", location.pathname + location.search);
        setNavigation((current) => ({
          link: { kind: "none" },
          revision: current.revision + 1,
        }));
        setWorkspace(next);
      }}
    />
  );
}
function WorkspaceApp({
  workspace,
  onWorkspaceChange,
  initialLink,
}: {
  workspace: Workspace;
  onWorkspaceChange: (workspace: Workspace) => void;
  initialLink: ParsedLink;
}) {
  const [api] = useState(() => apiFor(workspace));
  const [available, setAvailable] = useState<Workspace[]>(["local"]);
  const recorded = workspace === "aws";
  const [target, setTarget] = useState(initialLink);
  const requestedView = target.kind === "view" ? target.value : null;
  const requestedService =
    requestedView?.service ??
    (target.kind === "legacy" ? target.service : undefined);
  const [page, setPage] = useState<string>(
    initialLink.kind === "view" ? initialLink.value.page : "Overview",
  );
  const [mode, setMode] = useState<"demo" | "live">(
    initialLink.kind === "view"
      ? initialLink.value.mode
      : localStorage.getItem("idp.portal.mode") === "live"
        ? "live"
        : "demo",
  );
  const [theme, setTheme] = useState(
    localStorage.getItem("idp.portal.theme") || "dark",
  );
  const [mobile, setMobile] = useState(false);
  const [services, setServices] = useState<Service[]>(
    mode === "demo" ? demoServices : [],
  );
  const [operations, setOperations] = useState<Operation[]>(
    mode === "demo" ? demoOperations : [],
  );
  const [selected, setSelected] = useState(
    requestedService ?? (mode === "demo" ? demoServices[0].id : ""),
  );
  const [selectedOperation, setSelectedOperation] = useState("");
  const [teams, setTeams] = useState<{ slug: string; role: string }[]>(
    mode === "demo" ? [{ slug: "platform", role: "writer" }] : [],
  );
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [connected, setConnected] = useState(false);
  const [observed, setObserved] = useState<string | null>(null);
  const [offset, setOffset] = useState(0);
  // Null means the reader has not picked a step, so the page opens on the current one.
  const [selectedNode, setNode] = useState<number | null>(
    requestedView?.step ? linkSteps.indexOf(requestedView.step) : null,
  );
  const [tab, setTab] = useState<string>(requestedView?.tab ?? "Overview");
  const [query, setQuery] = useState("");
  const [timelineFilter, setTimelineFilter] = useState("All events");
  const [requestFilter, setRequestFilter] = useState<RequestFilter>("all");
  const [replay, setReplay] = useState(false);
  const [cursor, setCursor] = useState(demoEvents.length - 1);
  const [playing, setPlaying] = useState(false);
  const [modal, setModal] = useState<
    "new" | "release" | "delete" | "connect" | "search" | null
  >(null);
  const [formStep, setFormStep] = useState(0);
  const [name, setName] = useState("");
  const [team, setTeam] = useState("platform");
  const [commit, setCommit] = useState("");
  const [confirmName, setConfirmName] = useState("");
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState<PendingRequest | null>(null);
  const [formError, setFormError] = useState("");
  const [toast, setToast] = useState("");
  const stage = useRef<Stage | null>(null);
  const motion = useMotion();
  const narrow = useMedia("(max-width: 900px)");
  const short = useMedia("(max-height: 820px)");
  const service = requestedService
    ? services.find((x) => x.id === requestedService)
    : (services.find((x) => x.id === selected) ?? services[0]);
  const demo = mode === "demo";
  const history = useServiceHistory(service?.id, !demo && connected, api);
  const currentOperation =
    operations.find(
      (x) =>
        x.service_id === service?.id && x.generation === service?.generation,
    ) ??
    history.page?.items.find((o) => o.generation === service?.generation) ??
    null;
  const linkedRequest = requestedView?.operation
    ? linkedOperation(service, requestedView.operation, [
        ...operations,
        ...(history.page?.items ?? []),
      ])
    : null;
  const operation = requestedView?.operation
    ? linkedRequest
    : ((selectedOperation && selectedOperation !== currentOperation?.id
        ? history.page?.items.find((o) => o.id === selectedOperation)
        : currentOperation) ?? currentOperation);
  const unavailableStep =
    !!requestedView?.step &&
    !!operation &&
    !stepAvailable(operation.kind, linkSteps.indexOf(requestedView.step));
  const targetBlocked =
    (!!requestedService && !service) ||
    (!!requestedView?.operation && !linkedRequest) ||
    unavailableStep;
  const historical =
    !!operation &&
    operation.generation < (service?.generation ?? operation.generation);
  const contentPage = targetBlocked ? null : page;
  const evidence = useOperationEvidence(operation, !demo && connected, api);
  const currentEvidence = useOperationEvidence(
    currentOperation,
    !demo && connected && page === "Services",
    api,
  );
  const observedRequests = loadedRequests(services, operations);
  const workflowEvents = useOperationEvents(operation, !demo && connected, api);
  const artifacts = useOperationArtifacts(
    operation,
    !demo && connected && tab === "Evidence",
    api,
  );
  const mayCreate =
    demo || (!recorded && connected && teams.some((t) => t.role === "writer"));
  const mayChange =
    !targetBlocked &&
    (demo ||
      (!recorded &&
        connected &&
        !historical &&
        !!service &&
        mayWrite(service.team, teams)));
  const maySubmit =
    demo ||
    (!recorded &&
      connected &&
      (pending
        ? mayWrite(requestTeam(pending, services), teams)
        : modal === "new"
          ? mayWrite(team, teams)
          : mayChange));
  const status = operation
    ? operationStatus(operation)
    : { label: "No operation selected", tone: "unknown" as Status };
  const defs = stages.map((x) => ({ ...x }));
  if (operation?.kind === "release")
    defs[1] = {
      ...defs[1],
      title: "Check existing ownership",
      system: "Release workflow",
      description:
        "Reuse the existing service ownership for the selected source.",
      condition: "The release workflow is bound to the original service.",
    };
  if (operation?.kind === "delete") {
    defs[2] = {
      ...defs[2],
      title: "Ordered service removal",
      system: "Deletion executor",
      description: "Wait for the dedicated, reviewed service removal path.",
      condition:
        "The original deletion executor provides its scoped action receipts.",
    };
    defs[5] = {
      ...defs[5],
      title: "Verify resource absence",
      system: "Independent verifier",
      description:
        "Desired absence does not prove that resources were removed.",
      condition: "Independent original-scope absence evidence is admitted.",
    };
  }
  const visibleNodes =
    operation?.kind === "delete"
      ? [0, 2, 5]
      : operation?.kind === "release"
        ? [0, 1, 3, 4, 5]
        : [0, 1, 2, 3, 4, 5];
  const wantedNode = selectedNode ?? (operation && nodeFor(operation)) ?? 0;
  const node = visibleNodes.includes(wantedNode) ? wantedNode : 0;
  const states =
    demo && service?.id === demoServices[0].id
      ? demoProjection(replay ? cursor : demoEvents.length - 1)
      : project(operation);
  const activeEvents: JourneyEvent[] =
    demo && service?.id === demoServices[0].id
      ? demoEvents.slice(0, replay ? cursor + 1 : demoEvents.length)
      : operation
        ? [
            ...snapshotEvents(operation).map((e): JourneyEvent => ({
              ...e,
              source: demo ? "demo" : "catalog",
            })),
            ...(!demo ? (workflowEvents.value?.events ?? []) : []),
          ].sort((a, b) => Date.parse(a.time) - Date.parse(b.time))
        : [];
  const events = activeEvents.filter(
    (e) =>
      (timelineFilter === "All events" || e.status === timelineFilter) &&
      `${e.title} ${e.detail}`.toLowerCase().includes(query.toLowerCase()),
  );
  const current = defs[node];
  const latestController = useRef<AbortController | null>(null);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("idp.portal.theme", theme);
    document
      .querySelector('meta[name="theme-color"]')
      ?.setAttribute("content", theme === "light" ? "#e8eaee" : "#08090c");
  }, [theme]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (e.repeat || busy || (modal && modal !== "search")) return;
        setModal("search");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, modal]);
  useEffect(() => {
    if (toast) {
      const id = setTimeout(() => setToast(""), 3500);
      return () => clearTimeout(id);
    }
  }, [toast]);
  useEffect(() => {
    if (!playing || !replay || !demo) return;
    const id = setInterval(
      () =>
        setCursor((c) => {
          if (c >= demoEvents.length - 1) {
            setPlaying(false);
            return c;
          }
          return c + 1;
        }),
      1200,
    );
    return () => clearInterval(id);
  }, [playing, replay, demo]);
  useEffect(() => {
    // The stage follows the replay from one step to the next.
    const at = demoEvents[cursor]?.node;
    if (replay && demo && at != null) setNode(at);
  }, [cursor, replay, demo]);
  useEffect(() => {
    setSelectedOperation("");
  }, [selected, mode, connected]);
  useEffect(() => {
    if (linkedRequest) setSelectedOperation(linkedRequest.id);
  }, [linkedRequest?.id]);
  useEffect(() => {
    localStorage.setItem("idp.portal.mode", mode);
    if (demo) {
      setServices(demoServices);
      setOperations(demoOperations);
      setSelected(requestedService ?? demoServices[0].id);
      setTeams([{ slug: "platform", role: "writer" }]);
      setConnected(false);
      setError("");
      setObserved(null);
      return;
    }
    setServices([]);
    setOperations([]);
    setTeams([]);
    setTeam("");
    setObserved(null);
    setConnected(false);
    setSelected(requestedService ?? "");
    setError("");
    setPlaying(false);
    setReplay(false);
    setPending(null);
    let cancelled = false;
    if (configured())
      authenticate()
        .then((ok) => {
          if (cancelled) return;
          setConnected(ok);
          if (!ok) setError("Sign in to load your team workspace.");
        })
        .catch(() => {
          if (!cancelled)
            setError(
              "Sign-in could not be completed. Check the portal client configuration.",
            );
        });
    else
      setError(
        "Live connection needs the dedicated browser client. Your demo data is not shown in live mode.",
      );
    return () => {
      cancelled = true;
    };
  }, [mode]);
  useEffect(
    () =>
      onSessionLost(() => {
        latestController.current?.abort();
        setConnected(false);
        setServices([]);
        setOperations([]);
        setTeams([]);
        setSelected("");
        setObserved(null);
        setPending(null);
        if (!demo)
          setError("Your session ended. Sign in again to load your workspace.");
      }),
    [demo],
  );
  useEffect(() => {
    setAvailable(["local"]);
    if (demo || !connected) return;
    const controller = new AbortController();
    workspaces(controller.signal)
      .then((items) => {
        if (!controller.signal.aborted) setAvailable(items);
      })
      .catch(() => {
        /* The local workspace remains reachable during discovery failure. */
      });
    return () => controller.abort();
  }, [demo, connected]);
  useEffect(() => {
    if (demo || !connected) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      if (cancelled) return;
      if (document.hidden) {
        timer = setTimeout(load, 15000);
        return;
      }
      latestController.current?.abort();
      const controller = new AbortController();
      latestController.current = controller;
      try {
        setLoading(true);
        const [items, memberships] = await Promise.all([
          api.services(controller.signal, offset),
          api.teams(controller.signal),
        ]);
        if (cancelled) return;
        setServices(items);
        setOperations((xs) =>
          xs.filter((x) => items.some((s) => s.id === x.service_id)),
        );
        setTeams(memberships);
        setTeam((current) =>
          memberships.some((t) => t.slug === current && t.role === "writer")
            ? current
            : (memberships.find((t) => t.role === "writer")?.slug ?? ""),
        );
        setSelected((s) =>
          requestedService
            ? items.some((x) => x.id === requestedService)
              ? requestedService
              : ""
            : items.some((x) => x.id === s)
              ? s
              : (items[0]?.id ?? ""),
        );
        setObserved(new Date().toISOString());
        setError("");
      } catch (e) {
        if (!controller.signal.aborted && !cancelled)
          setError(
            e instanceof Error
              ? e.message
              : "Connection interrupted. Last observations are retained.",
          );
      } finally {
        if (!cancelled) {
          setLoading(false);
          timer = setTimeout(load, 15000);
        }
      }
    }
    load();
    return () => {
      cancelled = true;
      clearTimeout(timer);
      latestController.current?.abort();
    };
  }, [mode, connected, offset, requestedService]);
  useEffect(() => {
    if (demo || !connected || !selected || !service) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    let controller: AbortController;
    async function load() {
      if (cancelled) return;
      if (document.hidden) {
        timer = setTimeout(load, 10000);
        return;
      }
      controller = new AbortController();
      try {
        const detail = await api.service(selected, controller.signal);
        if (!cancelled)
          setServices((items) =>
            items.map((x) => (x.id === selected ? detail : x)),
          );
        if (detail.operation_id) {
          const op = await api.operation(
            detail.operation_id,
            controller.signal,
          );
          if (cancelled) return;
          setOperations((items) => [
            ...items.filter((x) => x.service_id !== selected),
            op,
          ]);
          setServices((items) =>
            items.map((x) => (x.id === selected ? detail : x)),
          );
        }
      } catch (e) {
        if (!cancelled && !controller.signal.aborted)
          setError(
            e instanceof Error
              ? e.message
              : "Operation observation unavailable.",
          );
      } finally {
        if (!cancelled) timer = setTimeout(load, 10000);
      }
    }
    load();
    return () => {
      cancelled = true;
      controller?.abort();
      clearTimeout(timer);
    };
  }, [mode, connected, selected, service?.id]);

  function closeNavigation() {
    setMobile(false);
    document.querySelector<HTMLButtonElement>(".mobile-menu")?.focus();
  }
  function go(value: string) {
    setTarget({ kind: "none" });
    setPage(value);
    setMobile(false);
    window.history.replaceState(null, "", location.pathname + location.search);
    requestAnimationFrame(() =>
      document.querySelector<HTMLElement>("main h1")?.focus(),
    );
  }
  function select(s: Service) {
    setTarget({ kind: "none" });
    setSelectedOperation("");
    setSelected(s.id);
    window.history.replaceState(
      null,
      "",
      location.pathname + location.search + "#service=" + s.id,
    );
    setNode(null);
    setReplay(false);
    setPlaying(false);
  }
  function switchMode(next: "demo" | "live") {
    if (busy || next === mode) return;
    setTarget({ kind: "none" });
    window.history.replaceState(null, "", location.pathname + location.search);
    if (next === "demo" && recorded) {
      localStorage.setItem("idp.portal.mode", "demo");
      onWorkspaceChange("local");
      return;
    }
    setMode(next);
    localStorage.setItem("idp.portal.mode", next);
    setModal(null);
    setOffset(0);
    setQuery("");
    setPending(null);
  }
  function openForm(kind: "new" | "release" | "delete") {
    if (!demo && !(kind === "new" ? mayCreate : mayChange)) {
      setToast("Team write permission is required for this action.");
      return;
    }
    setModal(kind);
    setFormStep(0);
    setName("");
    setCommit("");
    setConfirmName("");
    setFormError("");
    const owner = identity();
    setPending(!demo && owner ? pendingFor(owner) : null);
  }
  function copy(value: string) {
    navigator.clipboard
      .writeText(value)
      .then(() => setToast("Copied to clipboard"))
      .catch(() => setToast("Clipboard unavailable"));
  }
  function copyView() {
    const view: ViewLink = { workspace, mode, page: page as ViewLink["page"] };
    if (service) view.service = service.id;
    if (
      operation &&
      service &&
      ["Overview", "Requests", "Activity", "Architecture"].includes(page)
    )
      view.operation = operation.id;
    if (operation && page === "Overview") {
      view.step = linkSteps[node];
      view.tab = tab as ViewLink["tab"];
    }
    copy(location.origin + location.pathname + viewLinkHash(view));
  }
  function rememberDestination() {
    if (identity()) return;
    try {
      if (requestedView?.mode === "live")
        sessionStorage.setItem(
          pendingViewKey,
          JSON.stringify({
            hash: viewLinkHash(requestedView),
            expires: Date.now() + 600000,
          }),
        );
      else sessionStorage.removeItem(pendingViewKey);
    } catch {
      /* Sign-in still works if the browser cannot retain a navigation preference. */
    }
  }
  async function submit() {
    if (!modal || !["new", "release", "delete"].includes(modal) || !maySubmit)
      return;
    setBusy(true);
    setFormError("");
    if (demo) {
      if (modal === "new") {
        const id = crypto.randomUUID();
        const opId = crypto.randomUUID();
        const time = new Date().toISOString();
        const s: Service = {
          id,
          name,
          team,
          template: "python-http",
          environment: "dev",
          generation: 1,
          desired_state: "present",
          observed_health: null,
          observed_at: null,
          created_at: time,
          operation_id: opId,
        };
        setServices((xs) => [...xs, s]);
        setOperations((xs) => [
          ...xs,
          {
            ...demoOperations[0],
            id: opId,
            service_id: id,
            state: "accepted",
            execution_step: "accepted",
            accepted_at: time,
            delivery_status: "pending",
            finished_at: null,
          },
        ]);
        setSelected(id);
      } else if (service) {
        const op: Operation = {
          ...demoOperations[1],
          id: crypto.randomUUID(),
          service_id: service.id,
          kind: modal === "delete" ? "delete" : "release",
          generation: service.generation + 1,
          accepted_at: new Date().toISOString(),
          requested_source_commit: modal === "release" ? commit : null,
        };
        setOperations((xs) => [
          ...xs.filter((x) => x.service_id !== service.id),
          op,
        ]);
        setServices((xs) =>
          xs.map((x) =>
            x.id === service.id
              ? {
                  ...x,
                  generation: op.generation,
                  desired_state: modal === "delete" ? "absent" : "present",
                }
              : x,
          ),
        );
      }
      setBusy(false);
      setModal(null);
      setNode(null);
      setPage("Overview");
      setToast(
        "Demo request accepted locally. No API or cloud action was sent.",
      );
      return;
    }
    const owner = identity();
    if (!owner) {
      setBusy(false);
      setFormError("Sign in before submitting.");
      return;
    }
    const body =
      modal === "new"
        ? { team, name, template: "python-http", environment: "dev" }
        : modal === "release"
          ? { expected_generation: service?.generation, source_commit: commit }
          : undefined;
    const p = pending ?? {
      owner,
      key: crypto.randomUUID(),
      label: modal === "new" ? name : (service?.name ?? ""),
      method: modal === "delete" ? "DELETE" : "POST",
      path:
        modal === "new"
          ? "/v1/services"
          : modal === "release"
            ? `/v1/services/${service?.id}/releases`
            : `/v1/services/${service?.id}?expected_generation=${service?.generation}`,
      body,
    };
    let accepted: Record<string, unknown>;
    try {
      savePending(p);
      setPending(p);
      accepted = await request(
        p.path,
        AbortSignal.timeout(15000),
        p.method,
        p.body,
        p.key,
      );
    } catch (e) {
      setFormError(
        e instanceof Error
          ? e.message
          : "Response unknown. Retry this exact request with the saved key.",
      );
      setBusy(false);
      return;
    }
    clearPending();
    setSelectedOperation("");
    history.refresh();
    setPending(null);
    setModal(null);
    setPage("Overview");
    setToast("Request accepted. Deployment or removal is not yet confirmed.");
    try {
      if (typeof accepted.service_id === "string") {
        const detail = await api.service(
          accepted.service_id,
          AbortSignal.timeout(15000),
        );
        setServices((xs) => [...xs.filter((x) => x.id !== detail.id), detail]);
        setSelected(detail.id);
      }
    } catch {
      setError(
        "The request was accepted, but its service snapshot could not be refreshed. Inspect the existing request before submitting another.",
      );
    } finally {
      setBusy(false);
    }
  }

  const openJourney = (s: Service) => {
    select(s);
    go("Overview");
  };
  const openStep = (index: number | null, view = "Overview") => {
    setNode(index);
    setTab(view);
  };
  const openEvidence = () => {
    openStep(null, "Evidence");
    go("Overview");
  };
  const inspect = (o: Operation) => {
    setSelectedOperation(o.id);
    openStep(null);
    go("Overview");
  };
  const isDemoJourney = demo && service?.id === demoServices[0].id;
  const notice = (
    <p className={"notice" + (!demo && error ? " warning" : "")}>
      {demo ? (
        <>
          <strong>Demo workspace.</strong> Illustrative services and events.
          Actions stay in this browser; nothing is sent to AWS.
        </>
      ) : error ? (
        <>
          <strong>Connection notice.</strong> {error}{" "}
          {observed &&
            "Last loaded data is retained; current state may have changed."}
        </>
      ) : (
        <>
          <strong>
            {recorded ? "Recorded AWS catalog." : "Live catalog."}
          </strong>{" "}
          {loading
            ? "Refreshing…"
            : `Last list observation: ${dateLabel(observed)}.`}{" "}
          {recorded
            ? "Read only. Health and outcomes retain their recorded dates; current AWS health has not been checked."
            : "Catalog connectivity does not establish current workload health."}
        </>
      )}{" "}
      <button className="link" onClick={() => setModal("connect")}>
        {demo ? "Connect live API" : "Connection settings"}
      </button>
    </p>
  );
  const renderHistory = () => (
    <OperationHistory
      services={services}
      service={service}
      page={history.page}
      selectedId={operation?.id}
      loading={history.loading}
      error={history.error}
      onService={select}
      onSelect={inspect}
      onRefresh={() => {
        setSelectedOperation("");
        history.refresh();
      }}
      onOlder={history.older}
    />
  );
  const renderTimeline = (full: boolean) => (
    <section className="panel timeline-panel">
      <div className="panel-head">
        <div>
          <h2>What happened</h2>
          <p className="muted">
            {activeEvents.length}{" "}
            {demo
              ? "illustrative events"
              : workflowEvents.value?.coverage === "saved_workflow_history"
                ? "events from the catalog and the saved workflow"
                : activeEvents.length === 1
                  ? "catalog snapshot"
                  : "catalog snapshots"}
            {service ? ` for ${service.name}` : ""}
          </p>
        </div>
        {full && (
          <div className="timeline-tools">
            <label className="input-search">
              <Search size={16} strokeWidth={1.7} />
              <input
                aria-label="Search events"
                placeholder="Filter events"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
            <select
              aria-label="Event status"
              value={timelineFilter}
              onChange={(e) => setTimelineFilter(e.target.value)}
            >
              <option>All events</option>
              <option value="complete">Completed</option>
              <option value="active">Active</option>
              <option value="waiting">Waiting</option>
              <option value="failed">Failed</option>
            </select>
          </div>
        )}
      </div>
      <div className="events timeline">
        {events.map((e) => (
          <button
            className="event"
            key={e.id}
            disabled={e.node === null}
            onClick={() => {
              if (e.node !== null) setNode(e.node);
              setTab("Activity");
              if (page === "Activity") setPage("Overview");
              window.scrollTo({ top: 0 });
            }}
          >
            <time dateTime={e.time}>
              {new Date(e.time).toLocaleTimeString([], {
                hour: "2-digit",
                minute: "2-digit",
                second: "2-digit",
              })}
            </time>
            <span className={"event-dot " + e.status} />
            <span>
              <strong>{e.title}</strong>
              <span>{e.detail}</span>
              {!demo && (
                <small>
                  {e.source === "saved_history" ? "Saved workflow" : "Catalog"}
                </small>
              )}
            </span>
          </button>
        ))}
        {!events.length && (
          <div className="empty">No matching recorded events.</div>
        )}
      </div>
      {!demo && (
        <p className="panel-foot">
          {workflowEvents.loading ? "Loading saved workflow events… " : ""}
          {workflowEvents.error
            ? `Saved workflow history could not be loaded. ${workflowEvents.error} `
            : ""}
          {workflowEvents.value?.coverage === "saved_workflow_history"
            ? `${workflowEvents.value.events.length} of ${workflowEvents.value.raw_event_count} saved events shown; ${workflowEvents.value.omitted_event_count} internal or unsupported events omitted. Read at ${dateLabel(workflowEvents.value.observed_at)}. `
            : "Catalog acceptance and outcome snapshots only. No reviewed saved workflow export is available in this view. "}
          Event colors describe individual records. Activity completion and
          signal receipt do not prove resource health. This full dated timeline
          is separate from the recorded replay cursor. No live stream runs.
        </p>
      )}
    </section>
  );
  const count = (filter: RequestFilter) =>
    observedRequests.filter((o) => matchesRequest(o, filter)).length;
  const numbers: {
    value: number;
    label: string;
    note: string;
    onOpen: () => void;
  }[] = [
    {
      value: services.length,
      label: services.length === 1 ? "Service" : "Services",
      note: demo ? "Examples in this demo" : "On this catalog page",
      onOpen: () => go("Services"),
    },
    {
      value: services.filter((s) => s.observed_health === "healthy").length,
      label: "Healthy when last seen",
      note: "Each observation has its own date",
      onOpen: () => go("Services"),
    },
    {
      value: count("operator"),
      label: "Awaiting operator",
      note: "Accepted, with delivery held",
      onOpen: () => {
        setRequestFilter("operator");
        go("Requests");
      },
    },
    {
      value: count("attention"),
      label: count("attention") === 1 ? "Needs attention" : "Need attention",
      note: "Failed or unclear results",
      onOpen: () => {
        setRequestFilter("attention");
        go("Requests");
      },
    },
  ];

  return (
    <div className="app" data-page={page.toLowerCase()}>
      <a className="skip" href="#main">
        Skip to content
      </a>
      <StageCanvas
        view={stageView({
          page: contentPage,
          narrow,
          short,
          replaying: replay,
          visible: visibleNodes,
          states,
          selected: node,
          theme,
          still: motion.still,
        })}
        fadeOver={contentPage === "Overview" ? 0.8 : 0.5}
        onReady={(next) => {
          stage.current = next;
        }}
      />
      <TopBar
        page={page}
        open={mobile}
        demo={demo}
        connected={connected}
        workspace={
          demo
            ? "Demo workspace"
            : recorded
              ? "Retained AWS, read only"
              : connected
                ? "Live workspace"
                : "Not connected"
        }
        theme={theme}
        still={motion.still}
        motionLocked={motion.reduced}
        mayCreate={mayCreate}
        onPage={go}
        onOpen={() => {
          setMobile(true);
          requestAnimationFrame(() =>
            document
              .querySelector<HTMLButtonElement>(".mobile-navigation-close")
              ?.focus(),
          );
        }}
        onClose={closeNavigation}
        onSearch={() => setModal("search")}
        onTheme={() => setTheme((x) => (x === "dark" ? "light" : "dark"))}
        onMotion={motion.toggle}
        onWorkspace={() => setModal("connect")}
        onNew={() => openForm("new")}
      />
      <main id="main" key={contentPage ?? "linked"}>
        {contentPage === "Overview" ? (
          <JourneyHero
            stage={stage}
            service={service}
            services={services}
            operation={operation}
            status={status}
            sentence={
              isDemoJourney && replay
                ? demoEvents[cursor].detail
                : service
                  ? requestSentence(
                      operation,
                      states,
                      defs.map((d) => d.title),
                    )
                  : leads.Overview
            }
            steps={defs}
            states={states}
            visible={visibleNodes}
            selected={node}
            notice={notice}
            historical={
              historical
                ? `Viewing generation ${operation?.generation}. Current service intent and health belong to generation ${service?.generation}. Release and removal controls are disabled while inspecting earlier operations.`
                : null
            }
            replay={
              isDemoJourney
                ? {
                    open: replay,
                    playing,
                    cursor,
                    events: demoEvents,
                    onToggle: () => {
                      setReplay(!replay);
                      setPlaying(!replay);
                      setCursor(0);
                    },
                    onPlay: () => {
                      if (!playing && cursor === demoEvents.length - 1)
                        setCursor(0);
                      setPlaying((x) => !x);
                    },
                    onSeek: (next) => {
                      setCursor(next);
                      setPlaying(false);
                    },
                  }
                : null
            }
            copyable={!targetBlocked && (demo || connected)}
            onService={select}
            onStep={(i) => openStep(i, tab)}
            onCopy={copyView}
            onReturn={() => {
              setTarget({ kind: "none" });
              setSelectedOperation("");
              window.history.replaceState(
                null,
                "",
                location.pathname + location.search,
              );
            }}
          >
            <StepInspector
              step={node}
              title={current.title}
              system={current.system}
              description={current.description}
              condition={current.condition}
              state={states[node]}
              tab={tab}
              events={activeEvents}
              operation={operation}
              demo={demo}
              evidence={evidence}
              artifacts={artifacts}
              repository={repo}
              onTab={setTab}
            />
          </JourneyHero>
        ) : (
          <header className="page-heading">
            <h1 tabIndex={-1}>
              {page === "Overview" ? "Your developer workspace" : page}
            </h1>
            <p className="lead">{leads[page]}</p>
            {notice}
            <button
              disabled={targetBlocked || (!demo && !connected)}
              onClick={copyView}
            >
              Copy view link
            </button>
          </header>
        )}
        <div className="sections">
          {target.kind === "invalid" && (
            <div className="navigation-notice" role="status">
              This view link is invalid or unsupported. Its parameters were
              ignored; no linked request is selected.
            </div>
          )}
          {targetBlocked && (
            <div className="navigation-notice" role="status">
              <h2>
                {!demo && !connected
                  ? "Sign in to resolve this view"
                  : loading || history.loading || (!demo && !observed)
                    ? "Resolving linked view…"
                    : unavailableStep
                      ? "Step unavailable for this request"
                      : !service
                        ? "Linked service unavailable in this loaded catalog page"
                        : "Linked request unavailable in loaded history"}
              </h2>
              <p>
                Links do not grant access. Only authorized loaded records can
                resolve this destination; no other request is substituted. A
                service or request may be outside this bounded viewing window,
                unavailable or not permitted. Use normal workspace navigation to
                leave the linked view.
              </p>
              <button
                onClick={() => {
                  setSelectedOperation("");
                  go("Overview");
                }}
              >
                Open loaded workspace
              </button>
            </div>
          )}
          {contentPage === "Overview" && (
            <>
              <div className="numbers">
                {numbers.map((n) => (
                  <button key={n.label} onClick={n.onOpen}>
                    <strong>{n.value}</strong>
                    <span>{n.label}</span>
                    <small>{n.note}</small>
                  </button>
                ))}
              </div>
              <div className="split">
                {renderTimeline(false)}
                <section className="panel requests-panel">
                  <div className="panel-head">
                    <div>
                      <h2>Requests</h2>
                      <p className="muted">
                        Acceptance is separate from execution
                      </p>
                    </div>
                    <button
                      className="icon-btn"
                      aria-label="View requests"
                      onClick={() => go("Requests")}
                    >
                      <ArrowUpRight size={20} strokeWidth={1.6} />
                    </button>
                  </div>
                  <div className="events">
                    {operations.slice(0, 5).map((o) => {
                      const s = services.find((x) => x.id === o.service_id);
                      const st = operationStatus(o);
                      return (
                        <button
                          className="event"
                          key={o.id}
                          onClick={() => {
                            if (s) select(s);
                            setNode(null);
                            window.scrollTo({ top: 0 });
                          }}
                        >
                          <span>
                            <strong>{s?.name ?? "Service request"}</strong>
                            <span>
                              {o.kind}, generation {o.generation}
                            </span>
                          </span>
                          <Badge tone={st.tone}>{st.label}</Badge>
                        </button>
                      );
                    })}
                    {!operations.length && (
                      <div className="empty">No request is loaded yet.</div>
                    )}
                  </div>
                </section>
              </div>
            </>
          )}
          {contentPage === "Services" && (
            <>
              <ServiceGrid
                services={services}
                operations={operations}
                selected={service?.id}
                recorded={recorded}
                demo={demo}
                connected={connected}
                mayCreate={mayCreate}
                still={motion.still}
                error={error}
                statesFor={(s, o) =>
                  demo && s.id === demoServices[0].id
                    ? demoProjection(demoEvents.length - 1)
                    : project(o)
                }
                onOpen={openJourney}
                onNew={() => openForm("new")}
                onConnect={() => setModal("connect")}
                paging={
                  demo
                    ? null
                    : {
                        page: Math.floor(offset / 50) + 1,
                        onPrevious:
                          offset > 0
                            ? () => setOffset((x) => Math.max(0, x - 50))
                            : undefined,
                        onNext:
                          services.length >= 50
                            ? () => setOffset((x) => x + 50)
                            : undefined,
                      }
                }
              />
              {service && (
                <ServiceControlCenter
                  service={service}
                  services={services}
                  operation={currentOperation}
                  evidence={currentEvidence.value}
                  loading={currentEvidence.loading}
                  error={currentEvidence.error}
                  canChange={mayChange}
                  demo={demo}
                  restriction={
                    recorded
                      ? "Recorded AWS workspace is read only, including for team writers."
                      : historical
                        ? "Return to the current request before making changes."
                        : !mayChange
                          ? "Read-only team access."
                          : ""
                  }
                  onService={select}
                  onRequest={() => {
                    setSelectedOperation("");
                    openStep(null);
                    go("Overview");
                  }}
                  onEvidence={() => {
                    setSelectedOperation("");
                    openEvidence();
                  }}
                  onRelease={() => openForm("release")}
                  onDelete={() => openForm("delete")}
                />
              )}
            </>
          )}
          {contentPage === "Requests" && (
            <>
              <ObservedRequests
                services={services}
                operations={operations}
                filter={requestFilter}
                onFilter={setRequestFilter}
                onSelect={openJourney}
                demo={demo}
              />
              {!demo && renderHistory()}
              <OperationComparison
                key={`${mode}:${service?.id ?? "none"}`}
                service={service}
                page={demo ? null : history.page}
                loading={history.loading}
                error={history.error}
                active={!demo && connected}
                demo={demo}
                client={api}
                onInspect={inspect}
              />
            </>
          )}
          {contentPage === "Activity" && (
            <>
              {renderTimeline(true)}
              {!demo && connected && (
                <RecordedReplay
                  operation={operation}
                  history={workflowEvents.value}
                  loading={workflowEvents.loading}
                  error={workflowEvents.error}
                />
              )}
            </>
          )}
          {contentPage === "Architecture" && (
            <ArchitectureExplorer
              key={`${mode}:${service?.id ?? ""}:${operation?.id ?? ""}`}
              services={services}
              service={service}
              operation={operation}
              evidence={evidence.value}
              history={workflowEvents.value}
              demo={demo}
              still={motion.still}
              onService={select}
              onHistory={() => go("Requests")}
              onEvidence={openEvidence}
              onTimeline={() => {
                setQuery("");
                setTimelineFilter("All events");
                go("Activity");
              }}
            />
          )}
          {contentPage === "Documentation" && (
            <ul className="guides">
              {guides.map(([title, text, path]) => (
                <li key={title}>
                  <a
                    href={
                      repo +
                      (path === "evidence" ? "/tree/main/" : "/blob/main/") +
                      path
                    }
                    target="_blank"
                    rel="noreferrer"
                  >
                    <strong>{title}</strong>
                    <span>{text}</span>
                    <ArrowUpRight size={26} strokeWidth={1.3} />
                  </a>
                </li>
              ))}
            </ul>
          )}
        </div>
        <footer className="workspace-footer">
          <span>
            {demo
              ? "Demo data, no infrastructure access"
              : observed
                ? "Catalog snapshot, current health is separate"
                : "Live mode, sign-in required"}
          </span>
          <a href={repo} target="_blank" rel="noreferrer">
            View source <ArrowUpRight size={14} />
          </a>
        </footer>
      </main>
      {toast && (
        <div className="toast" role="status">
          <CheckCircle2 size={17} />
          {toast}
        </div>
      )}
      {modal === "search" && (
        <Modal title="Jump to your workspace" onClose={() => setModal(null)}>
          <CommandPalette
            commands={navigationCommands(services, [
              ...operations,
              ...(history.page?.items ?? []),
            ])}
            onSelect={(command) => {
              if (command.service) {
                const destination = services.find(
                  (s) => s.id === command.service,
                );
                if (!destination) return;
                select(destination);
                if (command.operation) setSelectedOperation(command.operation);
                setNode(null);
                setTab("Overview");
              }
              go(command.page);
              setModal(null);
            }}
          />
        </Modal>
      )}
      {modal === "connect" && (
        <Modal title="Choose your workspace" onClose={() => setModal(null)}>
          <p className="muted">
            Explore locally or connect through your dedicated browser identity.
          </p>
          <div className="connection-options">
            <button
              className={demo ? "chosen" : ""}
              onClick={() => switchMode("demo")}
            >
              <Layers3 size={23} />
              <strong>Demo workspace</strong>
              <p>
                Explore deterministic examples. No login, API calls or AWS
                changes.
              </p>
              <span>
                Open demo <ArrowRight size={14} />
              </span>
            </button>
            <div className={!demo ? "chosen" : ""}>
              <ShieldCheck size={23} />
              <strong>Live catalog</strong>
              <p>
                {configured()
                  ? "Sign in with the configured portal client. Team permissions are enforced by the API."
                  : "Configure the dedicated platform-portal client and a compatible API before connecting."}
              </p>
              <button
                className="primary"
                onClick={() => {
                  rememberDestination();
                  if (mode !== "live") switchMode("live");
                  if (configured())
                    authenticate(true).catch(() =>
                      setError(
                        "Sign-in unavailable. Check the dedicated portal client.",
                      ),
                    );
                  else {
                    setError(
                      "Live sign-in is not configured. Follow portal/README.md; no CLI tokens are used.",
                    );
                    setModal(null);
                  }
                }}
              >
                {configured() ? "Sign in to workspace" : "Open live setup"}
                <ArrowRight size={14} />
              </button>
            </div>
          </div>
          <p className="small muted">
            Access and refresh tokens stay in SDK memory. No CLI session file is
            used.
          </p>
          {connected && (
            <div className="workspace-choices" aria-label="Catalog workspace">
              {available.map((choice) => (
                <button
                  key={choice}
                  className={workspace === choice ? "chosen" : ""}
                  disabled={busy || workspace === choice}
                  onClick={() => {
                    if (!busy) {
                      onWorkspaceChange(choice);
                    }
                  }}
                >
                  {choice === "aws"
                    ? "Retained AWS · Read only"
                    : "Local development"}
                </button>
              ))}
              <p className="small muted">
                Switching clears the displayed catalog, history and evidence.
                Saved local request identities are retained.
              </p>
            </div>
          )}
          {connected && (
            <p className="small muted">
              {accountLabel()}.{" "}
              {teams.length
                ? teams.map((t) => `${t.slug}: ${t.role}`).join(" · ")
                : "Team permissions are loading."}
            </p>
          )}
          {connected && (
            <button
              className="text-btn"
              onClick={() => {
                setConnected(false);
                setServices([]);
                setOperations([]);
                signOut();
              }}
            >
              Sign out
            </button>
          )}
        </Modal>
      )}
      {modal && ["new", "release", "delete"].includes(modal) && (
        <Modal
          title={
            modal === "new"
              ? "Create a service"
              : modal === "release"
                ? "Request a release"
                : "Request service deletion"
          }
          onClose={() => {
            if (!busy) setModal(null);
          }}
        >
          <div className="form-mode">
            {demo ? (
              <Badge tone="waiting">Demo action · browser only</Badge>
            ) : (
              <Badge tone="active">Live API request</Badge>
            )}
          </div>
          {pending ? (
            <div className="pending-notice">
              <Info size={19} />
              <div>
                <strong>Previous request retained</strong>
                <p>
                  {pending.label} · {pending.method}. Retrying uses the same
                  immutable inputs and request key.
                </p>
                <code>{pending.key}</code>
              </div>
            </div>
          ) : modal === "new" ? (
            <>
              <div className="wizard-steps">
                {["Template", "Configure", "Review"].map((label, i) => (
                  <span
                    key={label}
                    className={
                      formStep === i ? "current" : formStep > i ? "done" : ""
                    }
                  >
                    {formStep > i ? <Check size={12} /> : i + 1}
                    <b>{label}</b>
                  </span>
                ))}
              </div>
              {formStep === 0 ? (
                <>
                  <p className="muted">
                    Start with the maintained golden path.
                  </p>
                  <button
                    className="template-choice"
                    onClick={() => setFormStep(1)}
                  >
                    <span className="python-mark">Py</span>
                    <span>
                      <strong>Python HTTP service</strong>
                      <small>
                        One maintained template · development environment
                      </small>
                    </span>
                    <CheckCircle2 size={20} />
                  </button>
                  <div className="template-features">
                    <span>
                      <Check size={13} />
                      Container delivery
                    </span>
                    <span>
                      <Check size={13} />
                      Scoped provisioning
                    </span>
                    <span>
                      <Check size={13} />
                      GitOps deployment
                    </span>
                  </div>
                </>
              ) : formStep === 1 ? (
                <div className="form-fields">
                  <label>
                    Service name
                    <input
                      autoFocus
                      value={name}
                      onChange={(e) =>
                        setName(e.target.value.trim().toLowerCase())
                      }
                      placeholder="e.g. inventory-api"
                      maxLength={40}
                    />
                    <small>
                      2–40 lowercase letters, digits or hyphens; start with a
                      letter.
                    </small>
                  </label>
                  <label>
                    Owner team
                    <select
                      value={team}
                      onChange={(e) => setTeam(e.target.value)}
                    >
                      {teams
                        .filter((t) => t.role === "writer")
                        .map((t) => (
                          <option key={t.slug}>{t.slug}</option>
                        ))}
                    </select>
                  </label>
                  <label>
                    Environment
                    <input value="Development (dev)" disabled />
                  </label>
                </div>
              ) : (
                <div className="review">
                  <h3>Review your request</h3>
                  <dl>
                    <dt>Name</dt>
                    <dd>{name}</dd>
                    <dt>Team</dt>
                    <dd>{team}</dd>
                    <dt>Template</dt>
                    <dd>python-http</dd>
                    <dt>Environment</dt>
                    <dd>dev</dd>
                  </dl>
                  <p>
                    Submitting accepts a durable request. It does not promise
                    deployment or bypass operator approval.
                  </p>
                </div>
              )}
            </>
          ) : modal === "release" ? (
            <div className="form-fields">
              <p>
                Release <strong>{service?.name}</strong> from generation{" "}
                {service?.generation}. The executor may remain held after
                acceptance.
              </p>
              <label>
                Source commit
                <input
                  autoFocus
                  value={commit}
                  onChange={(e) => setCommit(e.target.value.trim())}
                  placeholder="Full 40-character lowercase commit"
                  maxLength={40}
                />
              </label>
            </div>
          ) : (
            <div className="form-fields">
              <div className="pending-notice">
                <Info size={20} />
                <p>
                  This requests removal of <strong>{service?.name}</strong>.
                  Acceptance does not establish removal. Shared infrastructure
                  is outside this action.
                </p>
              </div>
              <label>
                Type the service name to confirm
                <input
                  autoFocus
                  value={confirmName}
                  onChange={(e) => setConfirmName(e.target.value)}
                  placeholder={service?.name}
                />
              </label>
            </div>
          )}
          {formError && (
            <div className="form-error" role="alert">
              {formError}
              {pending && (
                <p>
                  The request identity has been retained. Inspect current state
                  before creating another request.
                </p>
              )}
            </div>
          )}
          <div className="modal-actions">
            {modal === "new" && !pending && formStep > 0 ? (
              <button onClick={() => setFormStep((x) => x - 1)} disabled={busy}>
                <ArrowLeft size={14} />
                Back
              </button>
            ) : (
              <button onClick={() => setModal(null)} disabled={busy}>
                Close
              </button>
            )}
            {modal === "new" && !pending && formStep < 2 ? (
              <button
                className="primary"
                disabled={formStep === 1 && (!validName(name) || !team)}
                onClick={() => setFormStep((x) => x + 1)}
              >
                Continue
                <ArrowRight size={14} />
              </button>
            ) : (
              <button
                className={modal === "delete" ? "danger" : "primary"}
                disabled={
                  busy ||
                  (!pending && modal === "release" && !validCommit(commit)) ||
                  (!pending &&
                    modal === "delete" &&
                    confirmName !== service?.name) ||
                  !maySubmit
                }
                onClick={submit}
              >
                {busy
                  ? "Submitting…"
                  : pending
                    ? "Retry exact request"
                    : demo
                      ? "Submit demo request"
                      : "Submit request"}
                <ArrowRight size={14} />
              </button>
            )}
          </div>
        </Modal>
      )}
    </div>
  );
}
