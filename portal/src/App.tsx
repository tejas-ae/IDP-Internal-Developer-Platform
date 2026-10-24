import { useEffect, useRef, useState } from "react";
import type { ComponentType } from "react";
import {
  Activity,
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  BookOpen,
  Box,
  Boxes,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock3,
  Cloud,
  Command,
  Copy,
  ExternalLink,
  GitBranch,
  Info,
  Layers3,
  LayoutDashboard,
  LockKeyhole,
  Maximize2,
  Menu,
  Moon,
  Pause,
  Play,
  Plus,
  Radio,
  RotateCcw,
  Search,
  Server,
  ShieldCheck,
  Sun,
  Terminal,
  Workflow,
  X,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import {
  apiFor,
  workspaces,
  ApiError,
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
  duration,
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
import { OperationArtifacts } from "./OperationArtifacts";
import { RecordedReplay } from "./RecordedReplay";
import { ServiceControlCenter } from "./ServiceControlCenter";
import { ObservedRequests } from "./ObservedRequests";
import { ArchitectureExplorer } from "./ArchitectureExplorer";
import { OperationComparison } from "./OperationComparison";
import { CommandPalette } from "./CommandPalette";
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
type Icon = ComponentType<{
  size?: number;
  strokeWidth?: number;
  className?: string;
}>;
const icons: Record<string, Icon> = {
  shield: ShieldCheck,
  workflow: Workflow,
  cloud: Cloud,
  git: GitBranch,
  box: Box,
  check: CheckCircle2,
};
const nav = [
  ["Overview", LayoutDashboard],
  ["Services", Server],
  ["Requests", Workflow],
  ["Activity", Activity],
  ["Architecture", Boxes],
] as const;
const positions = [
  [120, 75],
  [430, 75],
  [740, 75],
  [740, 250],
  [430, 250],
  [120, 250],
];

function Badge({
  tone,
  children,
}: {
  tone: Status;
  children: React.ReactNode;
}) {
  return (
    <span className={"badge " + tone}>
      <i />
      {children}
    </span>
  );
}
function Modal({
  title,
  children,
  onClose,
}: {
  title: string;
  children: React.ReactNode;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [opener] = useState<HTMLElement | null>(() =>
    typeof document !== "undefined" &&
    document.activeElement instanceof HTMLElement
      ? document.activeElement
      : null,
  );
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => {
      dialog?.close();
      if (opener?.isConnected && document.activeElement === document.body)
        opener.focus({ preventScroll: true });
    };
  }, [opener]);
  return (
    <dialog
      ref={ref}
      className="modal"
      aria-labelledby="portal-dialog-title"
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === ref.current) onClose();
      }}
    >
      <div className="modal-title">
        <h2 id="portal-dialog-title">{title}</h2>
        <button
          className="icon-btn"
          onClick={onClose}
          aria-label="Close dialog"
        >
          <X size={18} />
        </button>
      </div>
      {children}
    </dialog>
  );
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
  const [engineer, setEngineer] = useState(false);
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
  const [selectedNode, setNode] = useState(
    requestedView?.step ? linkSteps.indexOf(requestedView.step) : 2,
  );
  const [tab, setTab] = useState<string>(requestedView?.tab ?? "Overview");
  const [query, setQuery] = useState("");
  const [timelineFilter, setTimelineFilter] = useState("All events");
  const [requestFilter, setRequestFilter] = useState<RequestFilter>("all");
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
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
  const drag = useRef<{ x: number; y: number; px: number; py: number } | null>(
    null,
  );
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
  const node = visibleNodes.includes(selectedNode) ? selectedNode : 0;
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
  const CurrentIcon = icons[current.icon];
  const latestController = useRef<AbortController | null>(null);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("idp.portal.theme", theme);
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
    setNode(0);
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
      setNode(0);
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
  const renderHistory = () => (
    <OperationHistory
      services={services}
      service={service}
      page={history.page}
      selectedId={operation?.id}
      loading={history.loading}
      error={history.error}
      onService={select}
      onSelect={(o) => {
        setSelectedOperation(o.id);
        setNode(0);
        setTab("Overview");
        go("Overview");
      }}
      onRefresh={() => {
        setSelectedOperation("");
        history.refresh();
      }}
      onOlder={history.older}
    />
  );
  const renderTimeline = () => (
    <section className="panel timeline-panel">
      <div className="panel-head">
        <div>
          <span className="eyebrow">WHAT HAPPENED</span>
          <h2>
            Request timeline{" "}
            <span className="count">{activeEvents.length}</span>
          </h2>
        </div>
        <span className="muted small">
          {demo
            ? "Illustrative events"
            : workflowEvents.value?.coverage === "saved_workflow_history"
              ? "Catalog + saved workflow"
              : "Catalog snapshots"}
        </span>
      </div>
      <div className="timeline-tools">
        <label className="input-search">
          <Search size={15} />
          <input
            aria-label="Search events"
            placeholder="Filter events…"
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
      <div className="events">
        {events.map((e) => (
          <button
            className="event"
            key={e.id}
            disabled={e.node === null}
            onClick={() => {
              if (e.node !== null) setNode(e.node);
              setTab("Activity");
              if (page === "Activity") setPage("Overview");
            }}
          >
            <span className={"event-dot " + e.status} />
            <span>
              <strong>{e.title}</strong>
              {!demo && (
                <small>
                  {e.source === "saved_history" ? "Saved workflow" : "Catalog"}
                </small>
              )}
              <span>{e.detail}</span>
            </span>
            <time>
              {new Date(e.time).toLocaleTimeString([], {
                hour: "2-digit",
                minute: "2-digit",
                second: "2-digit",
              })}
            </time>
            <ChevronRight size={14} />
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
  const renderServices = () => (
    <section className="panel services-panel">
      <div className="panel-head">
        <div>
          <span className="eyebrow">YOUR CATALOG</span>
          <h2>
            Services <span className="count">{services.length}</span>
          </h2>
        </div>
        <button
          className="text-btn"
          disabled={!mayCreate}
          onClick={() => openForm("new")}
        >
          Create service <Plus size={14} />
        </button>
      </div>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>Service</th>
              <th>Environment</th>
              <th>Latest request</th>
              <th>{recorded ? "Recorded health" : "Observed health"}</th>
              <th>Generation</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {services.map((s) => {
              const o = operations.find(
                (x) => x.service_id === s.id && x.generation === s.generation,
              );
              const st = o
                ? operationStatus(o)
                : { label: "Select to inspect", tone: "unknown" as Status };
              return (
                <tr
                  key={s.id}
                  className={s.id === service?.id ? "selected-row" : ""}
                >
                  <td>
                    <button
                      className="service-name"
                      onClick={() => openJourney(s)}
                    >
                      <span className="service-mark">
                        <Box size={17} />
                      </span>
                      <span>
                        <strong>{s.name}</strong>
                        <small>
                          {s.team} / {s.template}
                        </small>
                      </span>
                    </button>
                  </td>
                  <td>
                    <span className="environment">
                      <span />
                      {recorded ? "AWS (recorded)" : "Development"}
                    </span>
                  </td>
                  <td>
                    <Badge tone={st.tone}>{st.label}</Badge>
                  </td>
                  <td>
                    <span
                      className={
                        s.observed_health === "healthy" ? "text-green" : "muted"
                      }
                    >
                      {s.observed_health ?? "Unknown"}
                    </span>
                    <small className="block muted">
                      {s.observed_at
                        ? dateLabel(s.observed_at)
                        : "No observation"}
                    </small>
                  </td>
                  <td>
                    <code>g{s.generation}</code>
                    {s.desired_state === "absent" && (
                      <small className="block text-amber">
                        Absence requested
                      </small>
                    )}
                  </td>
                  <td>
                    <button
                      className="icon-btn"
                      onClick={() => openJourney(s)}
                      aria-label={"Open " + s.name}
                    >
                      <ArrowUpRight size={16} />
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {!services.length && (
        <div className="empty">
          <Server size={26} />
          <h3>
            {demo
              ? "Your services will appear here"
              : connected
                ? "No services yet"
                : "Connect your team workspace"}
          </h3>
          <p>
            {error ||
              "Create your first service using the maintained Python template."}
          </p>
          {!connected || mayCreate ? (
            <button
              className="primary"
              onClick={() =>
                demo || connected ? openForm("new") : setModal("connect")
              }
            >
              {demo
                ? "Create a demo service"
                : connected
                  ? "Create your first service"
                  : "Connect workspace"}
              <ArrowRight size={15} />
            </button>
          ) : (
            <p className="small muted">
              Read-only access. A team writer can submit a service request.
            </p>
          )}
        </div>
      )}
      {!demo && (
        <div className="pagination">
          <span>
            Page {Math.floor(offset / 50) + 1} · {services.length} services
            loaded
          </span>
          <button
            disabled={offset === 0}
            onClick={() => setOffset((x) => Math.max(0, x - 50))}
          >
            Previous
          </button>
          <button
            disabled={services.length < 50}
            onClick={() => setOffset((x) => x + 50)}
          >
            Next
          </button>
        </div>
      )}
    </section>
  );

  return (
    <div className="app">
      <a className="skip" href="#main">
        Skip to content
      </a>
      <aside
        id="workspace-navigation"
        className={"sidebar " + (mobile ? "open" : "")}
        onKeyDown={(event) => {
          if (event.key === "Escape" && mobile) {
            event.preventDefault();
            event.stopPropagation();
            closeNavigation();
          }
        }}
      >
        <button
          type="button"
          className="icon-btn mobile-navigation-close"
          aria-label="Close navigation"
          onClick={closeNavigation}
        >
          <X size={18} />
        </button>
        <a
          className="brand"
          href="#"
          onClick={(e) => {
            e.preventDefault();
            go("Overview");
          }}
        >
          <span className="brand-mark">
            <Boxes size={24} />
          </span>
          <span>
            IDP<span className="brand-sub">DEVELOPER PLATFORM</span>
          </span>
        </a>
        <button
          className="workspace-switch"
          onClick={() => setModal("connect")}
        >
          <span className="workspace-avatar">D</span>
          <span>
            <strong>{recorded ? "Retained AWS" : "Development"}</strong>
            <small>
              {demo
                ? "Demo workspace"
                : recorded
                  ? "Read only"
                  : "Team workspace"}
            </small>
          </span>
          <ChevronDown size={15} />
        </button>
        <span className="nav-label">WORKSPACE</span>
        <nav aria-label="Main navigation">
          {nav.map(([label, Icon]) => (
            <button
              key={label}
              className={page === label ? "active" : ""}
              aria-current={page === label ? "page" : undefined}
              onClick={() => go(label)}
            >
              <Icon size={18} />
              <span>{label}</span>
              {label === "Services" && (
                <span className="nav-count">{services.length}</span>
              )}
            </button>
          ))}
        </nav>
        <span className="nav-label">RESOURCES</span>
        <nav>
          <button
            className={page === "Documentation" ? "active" : ""}
            aria-current={page === "Documentation" ? "page" : undefined}
            onClick={() => go("Documentation")}
          >
            <BookOpen size={18} />
            Documentation
            <ArrowUpRight size={13} />
          </button>
          <a href={repo} target="_blank" rel="noreferrer">
            <GitBranch size={18} />
            Source repository
            <ArrowUpRight size={13} />
          </a>
        </nav>
        <div className="sidebar-bottom">
          <div className="sidebar-note">
            <Layers3 size={19} />
            <strong>A clearer path to delivery.</strong>
            <p>One request. Every handoff, in context.</p>
            <button
              onClick={() => {
                go("Overview");
                if (demo) {
                  setSelected(demoServices[0].id);
                  setReplay(true);
                  setCursor(0);
                }
              }}
            >
              Explore the journey <ArrowRight size={13} />
            </button>
          </div>
          <button className="profile" onClick={() => setModal("connect")}>
            <span className="profile-avatar">DV</span>
            <span>
              <strong>
                {demo ? "Developer" : connected ? accountLabel() : "Guest"}
              </strong>
              <small>
                {demo
                  ? "Exploring the platform"
                  : connected
                    ? "Authenticated workspace"
                    : "Not connected"}
              </small>
            </span>
            <ChevronDown size={14} />
          </button>
        </div>
      </aside>
      <div className="workspace-main">
        <header className="topbar">
          <button
            className="icon-btn mobile-menu"
            onClick={() => {
              if (mobile) return closeNavigation();
              setMobile(true);
              requestAnimationFrame(() =>
                document
                  .querySelector<HTMLButtonElement>(".mobile-navigation-close")
                  ?.focus(),
              );
            }}
            aria-label="Toggle navigation"
            aria-expanded={mobile}
            aria-controls="workspace-navigation"
          >
            <Menu size={20} />
          </button>
          <div className="breadcrumb">
            Workspace <ChevronRight size={13} />
            <strong>{page}</strong>
          </div>
          <button
            className="global-search"
            aria-label="Search workspace"
            onClick={() => setModal("search")}
          >
            <Search size={15} />
            <span>Search your workspace</span>
            <kbd>⌘ K</kbd>
          </button>
          <div className="top-actions">
            <button
              className="icon-btn"
              aria-label={
                theme === "dark"
                  ? "Switch to light theme"
                  : "Switch to dark theme"
              }
              onClick={() => setTheme((x) => (x === "dark" ? "light" : "dark"))}
            >
              {theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}
            </button>
            <span className="top-divider" />
            <button
              className={"mode-pill " + (demo ? "demo" : "live")}
              onClick={() => setModal("connect")}
            >
              <span />
              {demo
                ? "Demo workspace"
                : connected
                  ? "Signed in"
                  : "Live · disconnected"}
              <ChevronDown size={12} />
            </button>
          </div>
        </header>
        <main id="main">
          <div className="page-heading">
            <div>
              <div className="eyebrow">
                {recorded
                  ? "AWS / RECORDED"
                  : `DEVELOPMENT / ${demo ? "DEMO" : "LIVE"}`}
              </div>
              <h1 tabIndex={-1}>
                {page === "Overview" ? "Your developer workspace" : page}
              </h1>
              <p>
                {page === "Overview"
                  ? "From an idea to a service. See every handoff along the way."
                  : page === "Services"
                    ? "Your team’s services, intent and last observed state."
                    : page === "Requests"
                      ? "Accepted requests and their current execution boundaries."
                      : page === "Activity"
                        ? "Inspect recorded facts without filling in the gaps."
                        : page === "Architecture"
                          ? "Understand how the platform carries a request."
                          : "Run, understand and extend your platform."}
              </p>
            </div>
            <div className="page-actions">
              <button
                disabled={targetBlocked || (!demo && !connected)}
                onClick={copyView}
              >
                Copy view link
              </button>
              <button
                className="primary"
                onClick={() => openForm("new")}
                disabled={!mayCreate}
              >
                <Plus size={16} />
                New service
              </button>
            </div>
          </div>
          <div
            className={"context-banner " + (!demo && error ? "warning" : "")}
          >
            <Info size={15} />
            <span>
              {demo ? (
                <>
                  <strong>Demo workspace.</strong> Illustrative services and
                  events. Actions stay in this browser; nothing is sent to AWS.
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
              )}
            </span>
            <button onClick={() => setModal("connect")}>
              {demo ? "Connect live API" : "Connection settings"}
              <ArrowUpRight size={13} />
            </button>
          </div>
          {target.kind === "invalid" && (
            <div className="navigation-notice" role="status">
              This view link is invalid or unsupported. Its parameters were
              ignored; no linked request is selected.
            </div>
          )}
          {targetBlocked && (
            <div className="panel navigation-notice" role="status">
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
            <div className="metrics">
              <button onClick={() => go("Services")}>
                <span>
                  <Server size={15} />
                  {demo ? "Demo services" : "Services on this page"}
                </span>
                <strong>{services.length.toString().padStart(2, "0")}</strong>
                <ArrowUpRight
                  className="metric-arrow"
                  size={14}
                  aria-hidden="true"
                />
                <small>
                  {demo
                    ? "Deterministic workspace examples"
                    : "A bounded catalog page"}
                </small>
              </button>
              <button
                onClick={() => {
                  setRequestFilter("operator");
                  go("Requests");
                }}
              >
                <span>
                  <Workflow size={15} />
                  Awaiting operator
                </span>
                <strong>
                  {observedRequests
                    .filter((o) => matchesRequest(o, "operator"))
                    .length.toString()
                    .padStart(2, "0")}
                </strong>
                <ArrowUpRight
                  className="metric-arrow"
                  size={14}
                  aria-hidden="true"
                />
                <small>
                  {demo
                    ? "Accepted, with delivery held"
                    : "Among loaded operations"}
                </small>
              </button>
              <button
                onClick={() => {
                  setRequestFilter("attention");
                  go("Requests");
                }}
              >
                <span>
                  <Activity size={15} />
                  Needs attention
                </span>
                <strong>
                  {observedRequests
                    .filter((o) => matchesRequest(o, "attention"))
                    .length.toString()
                    .padStart(2, "0")}
                </strong>
                <ArrowUpRight
                  className="metric-arrow"
                  size={14}
                  aria-hidden="true"
                />
                <small>
                  {demo
                    ? "Inspect the failure example"
                    : "Among loaded operations"}
                </small>
              </button>
              <button onClick={() => go("Services")}>
                <span>
                  <Radio size={15} />
                  Live workload health
                </span>
                <strong className="muted">—</strong>
                <ArrowUpRight
                  className="metric-arrow"
                  size={14}
                  aria-hidden="true"
                />
                <small>
                  {demo
                    ? "Connect to inspect observations"
                    : "No global health endpoint"}
                </small>
              </button>
            </div>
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
              onService={select}
              onHistory={() => go("Requests")}
              onEvidence={() => {
                setNode(0);
                setTab("Evidence");
                go("Overview");
              }}
              onTimeline={() => {
                setQuery("");
                setTimelineFilter("All events");
                go("Activity");
              }}
            />
          )}
          {contentPage === "Overview" && (
            <div className="journey-layout">
              <section className="panel journey-panel">
                <div className="panel-head">
                  <div>
                    <span className="eyebrow">FOLLOW THE REQUEST</span>
                    <h2>Request Journey</h2>
                  </div>
                  <button
                    className={"mode-toggle " + (engineer ? "selected" : "")}
                    onClick={() => setEngineer((x) => !x)}
                  >
                    <Terminal size={14} />
                    {engineer ? "Engineer" : "Simple"} view
                  </button>
                </div>
                <div className="journey-selection">
                  <label>
                    <span className="service-mark">
                      <Box size={17} />
                    </span>
                    <select
                      aria-label="Select service journey"
                      value={service?.id ?? ""}
                      onChange={(e) => {
                        const s = services.find((x) => x.id === e.target.value);
                        if (s) select(s);
                      }}
                    >
                      {!services.length && (
                        <option value="">No service selected</option>
                      )}
                      {services.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  {service && (
                    <span className="journey-owner">
                      {service.team} <span>/</span> {service.environment}
                    </span>
                  )}
                  <span className="request-kind">
                    {operation?.kind ?? "request"} <span>·</span> g
                    {operation?.generation ?? "—"}
                  </span>
                  <Badge tone={status.tone}>{status.label}</Badge>
                </div>
                {historical && (
                  <p className="history-context" role="status">
                    Viewing generation {operation?.generation}. Current service
                    intent and health belong to generation {service?.generation}
                    . Release and removal controls are disabled while inspecting
                    earlier operations.
                    <button
                      className="link"
                      onClick={() => {
                        setTarget({ kind: "none" });
                        setSelectedOperation("");
                        window.history.replaceState(
                          null,
                          "",
                          location.pathname + location.search,
                        );
                      }}
                    >
                      Return to current operation
                    </button>
                  </p>
                )}
                <div
                  className="graph-viewport"
                  data-playing={replay && playing}
                  aria-label="Interactive request journey"
                  onPointerDown={(e) => {
                    if ((e.target as HTMLElement).closest("button")) return;
                    drag.current = {
                      x: e.clientX,
                      y: e.clientY,
                      px: pan.x,
                      py: pan.y,
                    };
                    e.currentTarget.setPointerCapture(e.pointerId);
                  }}
                  onPointerMove={(e) => {
                    if (drag.current)
                      setPan({
                        x: drag.current.px + e.clientX - drag.current.x,
                        y: drag.current.py + e.clientY - drag.current.y,
                      });
                  }}
                  onPointerUp={() => {
                    drag.current = null;
                  }}
                >
                  <div
                    className="graph"
                    style={{
                      transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
                    }}
                  >
                    <svg
                      viewBox="0 0 860 330"
                      className="edges"
                      aria-hidden="true"
                    >
                      <defs>
                        <linearGradient id="edge">
                          <stop stopColor="#626298" />
                          <stop offset="1" stopColor="#535364" />
                        </linearGradient>
                      </defs>
                      {(operation?.kind === "delete"
                        ? [
                            "M120 75 C300 75 560 75 740 75",
                            "M740 75 C850 75 850 250 120 250",
                          ]
                        : [
                            "M120 75 L430 75",
                            "M430 75 L740 75",
                            "M740 75 C850 75 850 250 740 250",
                            "M740 250 L430 250",
                            "M430 250 L120 250",
                          ]
                      ).map((d, i) => (
                        <path key={i} d={d} className="edge" />
                      ))}
                      <path
                        d="M430 75 L740 75"
                        className={
                          demo && states[2] === "active" ? "signal" : ""
                        }
                      />
                    </svg>
                    {visibleNodes.map((i) => {
                      const Icon = icons[defs[i].icon];
                      const s = states[i];
                      return (
                        <button
                          key={i}
                          className={
                            "journey-node " + s + (node === i ? " focused" : "")
                          }
                          style={{
                            left: `${positions[i][0] / 8.6}%`,
                            top: positions[i][1],
                          }}
                          onClick={() => {
                            setNode(i);
                            setTab("Overview");
                          }}
                          aria-pressed={node === i}
                        >
                          <span className="node-top">
                            <span className="node-icon">
                              <Icon size={19} />
                            </span>
                            <span className="node-state">
                              {s === "complete" ? (
                                <Check size={13} />
                              ) : s === "active" ? (
                                <Radio size={13} />
                              ) : s === "waiting" ? (
                                <Clock3 size={13} />
                              ) : s === "failed" ? (
                                <X size={13} />
                              ) : (
                                <span>—</span>
                              )}
                            </span>
                          </span>
                          <strong>{defs[i].title}</strong>
                          <small>{defs[i].system}</small>
                          <span className="node-bottom">
                            {s === "unknown"
                              ? "Not established"
                              : s === "active"
                                ? "In progress"
                                : s === "waiting"
                                  ? "Waiting"
                                  : s === "complete"
                                    ? "Recorded"
                                    : "Needs attention"}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                  <div className="graph-caption">
                    <span className="dot violet" />
                    {demo
                      ? "Illustrative journey · no cloud execution"
                      : "Conceptual dependencies · current snapshot only"}
                  </div>
                  <div className="graph-controls">
                    <button
                      aria-label="Zoom out"
                      onClick={() => setZoom((x) => Math.max(0.7, x - 0.1))}
                    >
                      <ZoomOut size={15} />
                    </button>
                    <span>{Math.round(zoom * 100)}%</span>
                    <button
                      aria-label="Zoom in"
                      onClick={() => setZoom((x) => Math.min(1.4, x + 0.1))}
                    >
                      <ZoomIn size={15} />
                    </button>
                    <button
                      aria-label="Fit journey"
                      onClick={() => {
                        setZoom(1);
                        setPan({ x: 0, y: 0 });
                      }}
                    >
                      <Maximize2 size={14} />
                    </button>
                  </div>
                </div>
                <div className="journey-footer">
                  <div className="legend">
                    <span>
                      <i className="dot green" />
                      Recorded
                    </span>
                    <span>
                      <i className="dot violet" />
                      Active
                    </span>
                    <span>
                      <i className="dot amber" />
                      Waiting
                    </span>
                    <span>
                      <i className="dot gray" />
                      Unknown
                    </span>
                  </div>
                  <button
                    className="text-btn"
                    disabled={!demo || service?.id !== demoServices[0].id}
                    onClick={() => {
                      setReplay((x) => !x);
                      setPlaying(false);
                      setCursor(0);
                    }}
                  >
                    <RotateCcw size={13} />
                    {replay ? "Exit replay" : "Explore demo replay"}
                  </button>
                </div>
                {replay && demo && service?.id === demoServices[0].id && (
                  <div className="replay">
                    <button
                      className="icon-btn"
                      onClick={() => {
                        if (!playing && cursor === demoEvents.length - 1)
                          setCursor(0);
                        setPlaying((x) => !x);
                      }}
                      aria-label={
                        playing ? "Pause demo replay" : "Play demo replay"
                      }
                    >
                      {playing ? <Pause size={16} /> : <Play size={16} />}
                    </button>
                    <input
                      type="range"
                      aria-label="Demo replay position"
                      min={0}
                      max={demoEvents.length - 1}
                      value={cursor}
                      onChange={(e) => {
                        setCursor(Number(e.target.value));
                        setPlaying(false);
                      }}
                    />
                    <span>
                      Demo event {cursor + 1}/{demoEvents.length}
                    </span>
                  </div>
                )}
              </section>
              <aside className="panel inspector">
                <div className="inspector-head">
                  <span className="node-icon">
                    <CurrentIcon size={21} />
                  </span>
                  <span className="eyebrow">STEP {node + 1} / INSPECTOR</span>
                  <button
                    className="icon-btn"
                    onClick={() => copy(current.title)}
                    aria-label="Copy step title"
                  >
                    <Copy size={14} />
                  </button>
                </div>
                <h2>{current.title}</h2>
                <p className="muted small">{current.system}</p>
                <div className="tabs" role="tablist" aria-label="Step details">
                  {["Overview", "Activity", "Technical", "Evidence"].map(
                    (t) => (
                      <button
                        key={t}
                        role="tab"
                        id={`step-tab-${t.toLowerCase()}`}
                        aria-controls="step-detail-panel"
                        tabIndex={t === tab ? 0 : -1}
                        aria-selected={t === tab}
                        onKeyDown={(e) => {
                          const values = [
                            "Overview",
                            "Activity",
                            "Technical",
                            "Evidence",
                          ];
                          let next = values.indexOf(t);
                          if (e.key === "ArrowRight") next = (next + 1) % 4;
                          else if (e.key === "ArrowLeft") next = (next + 3) % 4;
                          else if (e.key === "Home") next = 0;
                          else if (e.key === "End") next = 3;
                          else return;
                          e.preventDefault();
                          setTab(values[next]);
                          (
                            e.currentTarget.parentElement?.children[
                              next
                            ] as HTMLElement
                          )?.focus();
                        }}
                        onClick={() => setTab(t)}
                      >
                        {t}
                      </button>
                    ),
                  )}
                </div>
                <div
                  className="inspector-content"
                  key={`${operation?.id ?? "none"}:${node}:${tab}`}
                  id="step-detail-panel"
                  role="tabpanel"
                  aria-labelledby={`step-tab-${tab.toLowerCase()}`}
                  tabIndex={0}
                >
                  <Badge tone={states[node]}>
                    {states[node] === "active"
                      ? "In progress"
                      : states[node] === "complete"
                        ? "Recorded"
                        : states[node] === "waiting"
                          ? "Waiting"
                          : states[node] === "failed"
                            ? "Needs attention"
                            : "Not established"}
                  </Badge>
                  {tab === "Overview" ? (
                    <>
                      <h3>What happens here</h3>
                      <p>{current.description}</p>
                      <h3>Completion condition</h3>
                      <p>{current.condition}</p>
                      <div className="inspector-note">
                        <Info size={16} />
                        <span>
                          {demo
                            ? "This is an illustrative example. The timeline belongs to demo playback."
                            : "This is a current catalog projection. Earlier steps are not inferred as completed."}
                        </span>
                      </div>
                    </>
                  ) : tab === "Activity" ? (
                    <>
                      <h3>Related observations</h3>
                      {activeEvents
                        .filter((e) => e.node === node)
                        .map((e) => (
                          <div className="detail-event" key={e.id}>
                            <strong>{e.title}</strong>
                            <p>{e.detail}</p>
                            <small>
                              {e.source === "saved_history"
                                ? "Saved workflow"
                                : demo
                                  ? "Demo"
                                  : "Catalog"}{" "}
                              · {dateLabel(e.time)}
                            </small>
                          </div>
                        ))}
                      {!activeEvents.some((e) => e.node === node) && (
                        <p>
                          No step-level event is available. Missing history is
                          not a failed step.
                        </p>
                      )}
                    </>
                  ) : tab === "Technical" ? (
                    <>
                      <h3>Recorded fields</h3>
                      <dl>
                        <dt>Executor step</dt>
                        <dd>
                          <code>
                            {operation?.execution_step ?? "Unavailable"}
                          </code>
                        </dd>
                        <dt>Request state</dt>
                        <dd>{operation?.state ?? "Unavailable"}</dd>
                        <dt>Delivery</dt>
                        <dd>{operation?.delivery_status ?? "Unavailable"}</dd>
                        <dt>Attempts</dt>
                        <dd>{operation?.delivery_attempts ?? "Unavailable"}</dd>
                        {engineer && (
                          <>
                            <dt>Operation ID</dt>
                            <dd>
                              <code>{operation?.id ?? "Unavailable"}</code>
                            </dd>
                            <dt>Workflow ID</dt>
                            <dd>
                              <code>
                                {operation?.workflow_id ?? "Unavailable"}
                              </code>
                            </dd>
                          </>
                        )}
                      </dl>
                    </>
                  ) : (
                    <>
                      <h3>Evidence availability</h3>
                      <p>
                        {demo
                          ? "Demo events are synthetic illustrations. They are not AWS proof."
                          : "Catalog timestamps and operation references only. Intermediate step artifacts and current workload health are not established here."}
                      </p>
                      {!demo && evidence.loading && (
                        <p role="status">Loading recorded evidence…</p>
                      )}
                      {!demo && evidence.error && (
                        <p role="alert">{evidence.error}</p>
                      )}
                      {!demo && evidence.value && (
                        <>
                          <small className="block muted">
                            Observed {dateLabel(evidence.value.observed_at)} ·
                            Catalog summary
                          </small>
                          {evidence.value.records
                            .filter((r) => r.node === null || r.node === node)
                            .map((r) => (
                              <div className="evidence-record" key={r.id}>
                                <strong>{r.label}</strong>
                                {r.recorded_at && (
                                  <time>{dateLabel(r.recorded_at)}</time>
                                )}
                                <code>{r.value}</code>
                                {r.href && (
                                  <a
                                    className="link"
                                    href={r.href}
                                    target="_blank"
                                    rel="noreferrer"
                                  >
                                    Inspect recorded source{" "}
                                    <ExternalLink size={13} />
                                  </a>
                                )}
                              </div>
                            ))}
                          {!evidence.value.records.some(
                            (r) => r.node === null || r.node === node,
                          ) && (
                            <p>
                              No evidence reference is recorded for this step.
                            </p>
                          )}
                          <p className="small muted">
                            Source links identify code. They do not
                            independently prove that a step ran.
                          </p>
                        </>
                      )}
                      {!demo && (
                        <OperationArtifacts
                          value={artifacts.value}
                          loading={artifacts.loading}
                          error={artifacts.error}
                        />
                      )}
                      <a
                        className="link"
                        href={repo + "/tree/main/evidence"}
                        target="_blank"
                        rel="noreferrer"
                      >
                        Browse platform evidence <ExternalLink size={13} />
                      </a>
                      <small className="block muted">
                        Historical platform records are separate from this
                        selected request.
                      </small>
                    </>
                  )}
                </div>
              </aside>
            </div>
          )}
          {contentPage === "Requests" && (
            <ObservedRequests
              services={services}
              operations={operations}
              filter={requestFilter}
              onFilter={setRequestFilter}
              onSelect={openJourney}
              demo={demo}
            />
          )}
          {!demo &&
            connected &&
            ["Overview", "Requests", "Activity"].includes(
              contentPage ?? "",
            ) && (
              <RecordedReplay
                operation={operation}
                history={workflowEvents.value}
                loading={workflowEvents.loading}
                error={workflowEvents.error}
              />
            )}
          {!demo &&
            ["Overview", "Requests"].includes(contentPage ?? "") &&
            renderHistory()}
          {contentPage === "Requests" && (
            <OperationComparison
              key={`${mode}:${service?.id ?? "none"}`}
              service={service}
              page={demo ? null : history.page}
              loading={history.loading}
              error={history.error}
              active={!demo && connected}
              demo={demo}
              client={api}
              onInspect={(o) => {
                setSelectedOperation(o.id);
                setNode(0);
                setTab("Overview");
                go("Overview");
              }}
            />
          )}
          {contentPage === "Overview" && (
            <div className="lower-grid">
              {renderTimeline()}
              <section className="panel requests-panel">
                <div className="panel-head">
                  <div>
                    <span className="eyebrow">LATEST HANDOFFS</span>
                    <h2>Requests</h2>
                  </div>
                  <button
                    className="icon-btn"
                    aria-label="View requests"
                    onClick={() => go("Requests")}
                  >
                    <ArrowUpRight size={16} />
                  </button>
                </div>
                {operations.slice(0, 4).map((o) => {
                  const s = services.find((x) => x.id === o.service_id);
                  const st = operationStatus(o);
                  return (
                    <button
                      className="request-row"
                      key={o.id}
                      onClick={() => {
                        if (s) select(s);
                        setNode(nodeFor(o) ?? 0);
                      }}
                    >
                      <span className={"request-icon " + st.tone}>
                        {o.kind === "delete" ? (
                          <Box size={16} />
                        ) : o.kind === "release" ? (
                          <GitBranch size={16} />
                        ) : (
                          <Plus size={16} />
                        )}
                      </span>
                      <span>
                        <strong>{s?.name ?? "Service request"}</strong>
                        <small>
                          {o.kind} · {st.label}
                        </small>
                      </span>
                      <ChevronRight size={14} />
                    </button>
                  );
                })}
                <div className="panel-foot">
                  <LockKeyhole size={14} />
                  Acceptance is separate from execution.
                </div>
              </section>
            </div>
          )}
          {["Overview", "Services"].includes(contentPage ?? "") &&
            renderServices()}
          {contentPage === "Activity" && renderTimeline()}
          {contentPage === "Documentation" && (
            <div className="docs-grid">
              {[
                [
                  "Run the portal",
                  "Local startup, browser client configuration and the API boundary.",
                  "portal/README.md",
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
              ].map(([title, desc, path]) => (
                <a
                  className="panel doc-card"
                  href={
                    repo +
                    (path === "evidence" ? "/tree/main/" : "/blob/main/") +
                    path
                  }
                  key={title}
                  target="_blank"
                  rel="noreferrer"
                >
                  <BookOpen size={23} />
                  <h2>{title}</h2>
                  <p>{desc}</p>
                  <span>
                    Open guide <ArrowUpRight size={14} />
                  </span>
                </a>
              ))}
            </div>
          )}
          {service && contentPage === "Services" && (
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
                setNode(0);
                setTab("Overview");
                go("Overview");
              }}
              onEvidence={() => {
                setSelectedOperation("");
                setNode(0);
                setTab("Evidence");
                go("Overview");
              }}
              onRelease={() => openForm("release")}
              onDelete={() => openForm("delete")}
            />
          )}
          <footer className="workspace-footer">
            <span>
              <span className="dot violet" />
              IDP · Developer workspace
            </span>
            <span>
              {demo
                ? "Demo data · no infrastructure access"
                : observed
                  ? "Catalog snapshot · current health separate"
                  : "Live mode · authentication required"}
            </span>
            <a href={repo} target="_blank" rel="noreferrer">
              View source <ArrowUpRight size={12} />
            </a>
          </footer>
        </main>
      </div>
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
                setNode(0);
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
