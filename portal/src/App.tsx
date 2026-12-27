import { useEffect, useRef, useState } from "react";
import { ArrowUpRight, LogOut, Search } from "lucide-react";
import {
  apiFor,
  availableTemplates,
  workspaces,
  clearPending,
  pendingFor,
  request,
  wasRefused,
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
  canComeBack,
  dateLabel,
  describeSteps,
  isCancellable,
  isChangeable,
  isGone,
  nodeFor,
  operationStatus,
  project,
  runningVersion,
  shownSteps,
  snapshotEvents,
} from "./domain";
import type { JourneyEvent, Operation, Service, Status } from "./domain";
import type { OperationPage } from "./history";
import { OperationHistory } from "./OperationHistory";
import { RecordedReplay } from "./RecordedReplay";
import { ServiceControlCenter } from "./ServiceControlCenter";
import { ObservedRequests } from "./ObservedRequests";
import { ArchitectureExplorer } from "./ArchitectureExplorer";
import { OperationComparison } from "./OperationComparison";
import { CommandPalette } from "./CommandPalette";
import { DatabaseDialog, readyDatabases } from "./DatabaseDialog";
import { DeleteDialog } from "./DeleteDialog";
import { ReleaseDialog } from "./ReleaseDialog";
import { Journey } from "./Journey";
import { RequestDialog } from "./RequestDialog";
import type { RequestDraft } from "./RequestDialog";
import { ServiceGrid } from "./ServiceGrid";
import { Counting, SpendingPage } from "./SpendingPage";
import { inMonth, months, pace, price } from "./spending";
import type { Spending } from "./spending";
import { StepDetails } from "./StepDetails";
import { TopBar } from "./TopBar";
import { demoPath, entrance } from "./entry";
import Login from "./login/Login";
import { smoothly } from "./motion";
import { useTheme } from "./theme";
import { maker } from "./titles";
import { Badge, Farewell, Modal, Toast } from "./ui";
import { seemsHealthy } from "./health";
import { sourceFor } from "./repository";
import { requestSentence } from "./summary";
import {
  APPLICATION,
  demoTemplates,
  isApplication,
  isOwnApp,
  templateTitle,
  webService,
} from "./templates";
import {
  linkedOperation,
  linkSteps,
  navigationCommands,
  parseViewLink,
  restoredLink,
  stepAvailable,
  viewLinkHash,
} from "./navigationModel";
import type { ParsedLink, ViewLink } from "./navigationModel";
import {
  currentOutputs,
  currentRequests,
  loadedRequests,
  matchesRequest,
} from "./controlCenter";
import type { RequestFilter } from "./controlCenter";
import {
  useOperationEvents,
  useOperationArtifacts,
  useOperationEvidence,
  useServiceHistory,
} from "./useOperationRecords";
import { usePolled } from "./usePolled";
import { AgentAsks, ProposalDialog, ProposalList } from "./AgentProposals";
import { serviceName } from "./proposals";
import type { AgentAccess, Proposal } from "./proposals";
import { waitingPush } from "./demo/automatic";
import { DemoBrowser } from "./demo/DemoBrowser";
import { DemoGuide } from "./demo/DemoGuide";
import { DemoStrip } from "./demo/DemoStrip";
import { clockOf, outcomeOf } from "./demo/format";
import { LiveRun } from "./demo/LiveRun";
import { NextAction, PushNote, Ticker } from "./demo/Now";
import { PlanDialog } from "./demo/PlanDialog";
import { PushDialog } from "./demo/PushDialog";
import {
  canStop,
  eventsAt,
  evidenceAt,
  isOver,
  operationAt,
  paidAt,
  stageAt,
  statesAt,
} from "./demo/run";
import {
  archivedOf,
  demo as simulation,
  proposalsOf,
  operationsOf,
  servicesOf,
  useDemo,
} from "./demo/store";
import { isExample } from "./demo/world";
import type { Broken } from "./demo/world";

const leads: Record<string, string> = {
  Overview: "From an idea to a service. See every handoff along the way.",
  Services: "Your team’s services, what was asked for and what was last seen.",
  Spending: "What each service costs while it exists, counted live.",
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
    "Add a kind of service",
    "A folder with a form, a Terraform file and a list of what it may create.",
    "docs/SERVICE_TEMPLATES.md",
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
    const restored = restoredLink(raw, Date.now());
    if (restored) {
      history.replaceState(
        null,
        "",
        location.pathname + location.search + restored.hash,
      );
      return restored.link;
    }
  } catch {
    /* Invalid or unavailable session storage does not alter the destination. */
  }
  return direct;
}
export default function App({ demo }: { demo: boolean }) {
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
      // A link from the demo into the portal, or back, opens on the other side.
      const { page, address } = entrance(location);
      if ((page === "demo") !== demo) {
        location.assign(address);
        return;
      }
      const link = parseViewLink(location.hash);
      setNavigation((current) => ({ link, revision: current.revision + 1 }));
      if (link.kind === "view") setWorkspace(link.value.workspace);
    };
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, [demo]);
  return (
    <WorkspaceApp
      key={`${workspace}:${navigation.revision}`}
      demo={demo}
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
/** A release and a deletion change nothing that somebody has chosen. */
const unchanged = ({ name, team, template }: Service): RequestDraft => ({
  name,
  team,
  template,
  settings: {},
});
/** Nobody should have to think of a name before they can look around. */
function freeName(services: { name: string }[]) {
  for (let i = 1; ; i++) {
    const name = i === 1 ? "hello-api" : `hello-api-${i}`;
    if (!services.some((s) => s.name === name)) return name;
  }
}
/** In the demo everybody may do everything. */
const demoTeams = [{ slug: "platform", role: "writer" }];
function WorkspaceApp({
  demo,
  workspace,
  onWorkspaceChange,
  initialLink,
}: {
  demo: boolean;
  workspace: Workspace;
  onWorkspaceChange: (workspace: Workspace) => void;
  initialLink: ParsedLink;
}) {
  const [api] = useState(() => apiFor(workspace));
  const [available, setAvailable] = useState<Workspace[]>(["local"]);
  const recorded = workspace === "aws";
  // The guides are in the repository. Without a way into it, there is no page about them either.
  const source = sourceFor(!demo);
  const [target, setTarget] = useState(initialLink);
  const requestedView = target.kind === "view" ? target.value : null;
  const requestedService =
    requestedView?.service ??
    (target.kind === "legacy" ? target.service : undefined);
  const [page, setPage] = useState<string>(
    initialLink.kind === "view" &&
      (source || initialLink.value.page !== "Documentation")
      ? initialLink.value.page
      : initialLink.kind === "proposal"
        ? "Requests"
        : "Overview",
  );
  const [theme, toggleTheme] = useTheme();
  const [mobile, setMobile] = useState(false);
  const played = useDemo(demo);
  const [loadedServices, setServices] = useState<Service[]>([]);
  const [loadedOperations, setOperations] = useState<Operation[]>([]);
  const [loadedTeams, setTeams] = useState<{ slug: string; role: string }[]>(
    [],
  );
  const services = demo ? servicesOf(played) : loadedServices;
  const operations = demo ? operationsOf(played) : loadedOperations;
  const teams = demo ? demoTeams : loadedTeams;
  const [selected, setSelected] = useState(requestedService ?? "");
  const [selectedOperation, setSelectedOperation] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [connected, setConnected] = useState(false);
  /** The identity server has just sent somebody back, and its answer is still being checked. */
  const [arriving, setArriving] = useState(
    () =>
      !demo &&
      configured() &&
      new URLSearchParams(location.search).has("state"),
  );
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
  /** The request that is seen again. The platform can begin another one in the meantime. */
  const [replayed, setReplayed] = useState("");
  const [cursor, setCursor] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [modal, setModal] = useState<
    | "new"
    | "release"
    | "delete"
    | "database"
    | "account"
    | "search"
    | "plan"
    | "browser"
    | "push"
    | "proposal"
    | null
  >(initialLink.kind === "proposal" ? "proposal" : null);
  /** The proposal of an agent that somebody is looking at. */
  const [asking, setAsking] = useState(
    initialLink.kind === "proposal" ? initialLink.proposal : "",
  );
  const [linkedProposal, setLinkedProposal] = useState<Proposal | null>(null);
  const [agents, setAgents] = useState<AgentAccess | null>(null);
  /** The earlier version that the open release dialog is about. Null for the newest one. */
  const [earlier, setEarlier] = useState<Operation | null>(null);
  const [liveTemplates, setLiveTemplates] = useState(webService);
  const [busy, setBusy] = useState(false);
  const [switching, setSwitching] = useState(false);
  const [loadedArchive, setArchive] = useState<Service[] | null>(null);
  const [moving, setMoving] = useState(false);
  const [pending, setPending] = useState<PendingRequest | null>(null);
  const [formError, setFormError] = useState("");
  const [toast, setToast] = useState("");
  const service = requestedService
    ? services.find((x) => x.id === requestedService)
    : (services.find((x) => x.id === selected) ?? services[0]);
  const history = useServiceHistory(service?.id, !demo && connected, api);
  const historyPage: OperationPage | null = !demo
    ? history.page
    : service
      ? {
          service_id: service.id,
          items: operations
            .filter((o) => o.service_id === service.id)
            .sort((a, b) => b.generation - a.generation),
          next_before_generation: null,
          observed_at: new Date(played.now).toISOString(),
          coverage: "operation_snapshots",
        }
      : null;
  const currentOperation =
    operations.find(
      (x) =>
        x.service_id === service?.id && x.generation === service?.generation,
    ) ??
    historyPage?.items.find((o) => o.generation === service?.generation) ??
    null;
  const linkedRequest = requestedView?.operation
    ? linkedOperation(service, requestedView.operation, [
        ...operations,
        ...(historyPage?.items ?? []),
      ])
    : null;
  const chosen = requestedView?.operation
    ? linkedRequest
    : ((selectedOperation && selectedOperation !== currentOperation?.id
        ? historyPage?.items.find((o) => o.id === selectedOperation)
        : currentOperation) ?? currentOperation);
  const runOf = (o: Operation | null) =>
    demo ? played.runs.find((r) => r.request.id === o?.id) : undefined;
  const run = runOf(chosen);
  const playedService = played.world.services.find((s) => s.id === service?.id);
  const waiting =
    demo && playedService
      ? waitingPush(played.world, played.runs, playedService.id)
      : null;
  const log = run ? played.logOf(run) : [];
  const replay = !!run && replayed === run.request.id;
  // A finished request of the demo can be seen again. The whole page then belongs to that moment.
  const moment = (replay && log[cursor]?.time) || played.now;
  const operation = run ? operationAt(run, moment) : chosen;
  const unavailableStep =
    !!requestedView?.step &&
    !!operation &&
    !stepAvailable(
      operation.kind,
      linkSteps.indexOf(requestedView.step),
      service?.template,
    );
  const targetBlocked =
    (!!requestedService && !service) ||
    (!!requestedView?.operation && !linkedRequest) ||
    unavailableStep;
  const historical =
    !!operation &&
    operation.generation < (service?.generation ?? operation.generation);
  const contentPage = targetBlocked ? null : page;
  const read = useOperationEvidence(operation, !demo && connected, api);
  const evidence = run ? { ...read, value: evidenceAt(run, moment) } : read;
  const readCurrent = useOperationEvidence(
    currentOperation,
    !demo && connected && page === "Services",
    api,
  );
  const currentRun = runOf(currentOperation);
  const currentEvidence = currentRun
    ? { ...readCurrent, value: evidenceAt(currentRun, played.now) }
    : readCurrent;
  const requests = currentRequests(services, operations);
  const archived = demo ? archivedOf(played) : loadedArchive;
  const observedRequests = loadedRequests(services, requests);
  const workflowEvents = useOperationEvents(operation, !demo && connected, api);
  const artifacts = useOperationArtifacts(
    operation,
    !demo && connected && tab === "Evidence",
    api,
  );
  // Whatever only a recorded catalog knows is over, so it costs nothing any more.
  const live = !demo && connected && !recorded;
  const asked = usePolled(live, api.spending);
  const polledProposals = usePolled(live, api.proposals);
  const proposals = demo ? proposalsOf(played) : (polledProposals.value ?? []);
  const proposal =
    proposals.find((one) => one.id === asking) ??
    (linkedProposal?.id === asking ? linkedProposal : undefined);
  const spending: Spending | null = demo
    ? {
        items: paidAt(played.runs, played.now),
        asOf: played.now,
        seen: Date.now(),
      }
    : asked.value;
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
  const maySubmit = (team: string) =>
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
  const steps = describeSteps(
    operation?.kind,
    service?.template,
    !!operation?.version_of,
    operation?.trigger,
  );
  const titles = steps.map((x) => x.title);
  const visibleNodes = shownSteps(operation?.kind, service?.template);
  const wantedNode =
    selectedNode ??
    (run
      ? stageAt(run, moment).scene?.node
      : operation && nodeFor(operation)) ??
    0;
  const node = visibleNodes.includes(wantedNode) ? wantedNode : 0;
  const states = run
    ? statesAt(run, moment)
    : project(operation, service?.template);
  const templates = demo ? demoTemplates : liveTemplates;
  const startsOf = (kind?: string) =>
    templates.find((t) => t.name === kind)?.starts;
  const outputs =
    evidence.value?.records.filter((r) => r.kind === "output") ?? [];
  const reason = evidence.value?.records.find((r) =>
    r.id.endsWith(":reason"),
  )?.value;
  const activeEvents: JourneyEvent[] = run
    ? eventsAt(run, moment)
    : operation
      ? [
          ...snapshotEvents(operation),
          ...(workflowEvents.value?.events ?? []),
        ].sort((a, b) => Date.parse(a.time) - Date.parse(b.time))
      : [];
  const events = activeEvents.filter(
    (e) =>
      (timelineFilter === "All events" || e.status === timelineFilter) &&
      `${e.title} ${e.detail}`.toLowerCase().includes(query.toLowerCase()),
  );
  const current = steps[node];
  const latestController = useRef<AbortController | null>(null);
  useEffect(() => {
    // A phone paints the edge of its screen like the top of the page.
    const [light, dark] = demo
      ? ["#00335c", "#20150a"]
      : ["#004474", "#000000"];
    document
      .querySelector('meta[name="theme-color"]')
      ?.setAttribute("content", theme === "light" ? light : dark);
  }, [demo, theme]);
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
    if (!playing || !replay) return;
    if (cursor >= log.length - 1) {
      setPlaying(false);
      return;
    }
    const id = setTimeout(() => setCursor(cursor + 1), 650);
    return () => clearTimeout(id);
  }, [playing, replay, cursor, log.length]);
  const ended = played.runs.filter(
    (r) =>
      demo &&
      !isExample(played.world, r.request) &&
      ["done", "failed"].includes(stageAt(r, played.now).stage),
  );
  const endedBefore = useRef(ended.length);
  useEffect(() => {
    const [last] = ended.sort((a, b) => b.end! - a.end!);
    if (ended.length > endedBefore.current) setToast(outcomeOf(last));
    endedBefore.current = ended.length;
  }, [ended.length]);
  const seen = played.runs.filter(
    ({ request }) =>
      request.trigger === "push" && !isExample(played.world, request),
  );
  const seenBefore = useRef(seen.length);
  useEffect(() => {
    if (seen.length > seenBefore.current)
      setToast(`The platform has seen the push to ${seen[0].service.name}.`);
    seenBefore.current = seen.length;
  }, [seen.length]);
  useEffect(() => {
    setSelectedOperation("");
  }, [selected, connected]);
  useEffect(() => {
    if (linkedRequest) setSelectedOperation(linkedRequest.id);
  }, [linkedRequest?.id]);
  useEffect(() => {
    if (demo || !configured()) return;
    let cancelled = false;
    authenticate()
      .then((ok) => {
        if (!cancelled) setConnected(ok);
      })
      .catch(() => {
        if (!cancelled)
          setError(
            "The sign-in was not completed. Try again, or ask whoever runs the platform.",
          );
      })
      .finally(() => {
        if (!cancelled) setArriving(false);
      });
    return () => {
      cancelled = true;
    };
  }, [demo]);
  useEffect(
    () =>
      onSessionLost(() => {
        latestController.current?.abort();
        setConnected(false);
        setServices([]);
        setArchive(null);
        setOperations([]);
        setTeams([]);
        setSelected("");
        setObserved(null);
        setPending(null);
        setModal(null);
        setError("Your session has ended. Sign in again to go on.");
      }),
    [],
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
    const controller = new AbortController();
    availableTemplates(controller.signal)
      .then((items) => {
        if (!controller.signal.aborted) setLiveTemplates(items);
      })
      .catch(() => {
        /* An older API has no list. The web service works with every version. */
      });
    return () => controller.abort();
    // Whether something starts by itself can change, so every dialog asks again.
  }, [demo, connected, modal !== null]);
  useEffect(() => {
    // The link of an agent can lead to something that is not among the newest ones any more.
    if (!live || !asking || proposal || !polledProposals.value) return;
    api
      .proposal(asking, AbortSignal.timeout(15000))
      .then(setLinkedProposal)
      .catch(() => {
        setAsking("");
        setModal((open) => (open === "proposal" ? null : open));
        setToast("There is no such proposal for your teams.");
      });
  }, [live, asking, !proposal, !polledProposals.value]);
  useEffect(() => {
    if (!live || modal !== "account") return;
    // An older API does not know agents. Then there is nothing to show.
    api
      .agents(AbortSignal.timeout(15000))
      .then(setAgents)
      .catch(() => setAgents(null));
  }, [live, modal === "account"]);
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
  }, [demo, connected, offset, requestedService]);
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
        const op = detail.operation_id
          ? await api.operation(detail.operation_id, controller.signal)
          : null;
        if (cancelled) return;
        // Both together, so a card never stands there without its request.
        setServices((items) =>
          items.map((x) => (x.id === selected ? detail : x)),
        );
        if (op)
          setOperations((items) => [
            ...items.filter((x) => x.service_id !== selected),
            op,
          ]);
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
  }, [demo, connected, selected, service?.id]);

  function closeNavigation() {
    setMobile(false);
    document.querySelector<HTMLButtonElement>(".mobile-menu")?.focus();
  }
  /** `also` is what changes together with the page, so that nobody sees it half done. */
  function go(value: string, also?: () => void) {
    smoothly(
      "page",
      () => {
        also?.();
        setTarget({ kind: "none" });
        setPage(value);
        setMobile(false);
        window.history.replaceState(
          null,
          "",
          location.pathname + location.search,
        );
      },
      () =>
        document
          .querySelector<HTMLElement>("main h1")
          ?.focus({ preventScroll: true }),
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
    setReplayed("");
    setPlaying(false);
  }
  function openForm() {
    if (!demo && !mayCreate) {
      setToast("Team write permission is required for this action.");
      return;
    }
    setModal("new");
    setFormError("");
    const owner = identity();
    setPending(!demo && owner ? pendingFor(owner) : null);
  }
  const mayAsk = (s: Service) =>
    demo || (!recorded && connected && mayWrite(s.team, teams));
  const mayDelete = (s: Service, latest: Operation | null) =>
    (isChangeable(latest) || isCancellable(latest)) && mayAsk(s);
  const mayRelease = (s: Service, latest: Operation | null) =>
    isApplication(s.template) && isChangeable(latest) && mayAsk(s);
  function openChange(
    kind: "release" | "delete" | "database",
    s: Service,
    version: Operation | null = null,
  ) {
    select(s);
    setEarlier(version);
    setFormError("");
    const owner = identity();
    setPending(!demo && owner ? pendingFor(owner) : null);
    setModal(kind);
  }
  async function releaseEveryPush(s: Service, enabled: boolean) {
    setSwitching(true);
    try {
      if (demo) simulation.everyPush(s.id, enabled);
      const saved = demo
        ? enabled
        : await api.releaseEveryPush(s.id, enabled, AbortSignal.timeout(15000));
      setServices((all) =>
        all.map((x) => (x.id === s.id ? { ...x, every_push: saved } : x)),
      );
      setToast(
        saved
          ? "Every push is released from now on. The branch is looked at once a minute."
          : "Pushes are not released by themselves any more.",
      );
    } catch (e) {
      setToast(e instanceof Error ? e.message : "The switch was not saved.");
    } finally {
      setSwitching(false);
    }
  }
  function openProposal({ id }: Proposal) {
    setAsking(id);
    setFormError("");
    setModal("proposal");
  }
  async function switchAgents(on: boolean) {
    setSwitching(true);
    try {
      const allowed = await api.allowAgents(on, AbortSignal.timeout(15000));
      setAgents((x) => x && { ...x, allowed });
      polledProposals.refresh();
      setToast(
        allowed
          ? "Agents may work for you again."
          : "Every agent has stopped. What they asked for is taken back.",
      );
    } catch (e) {
      setToast(e instanceof Error ? e.message : "The switch was not saved.");
    } finally {
      setSwitching(false);
    }
  }
  /** Go to the service that came out of a proposal. */
  async function followProposal(serviceId: string, operationId: string) {
    const signal = AbortSignal.timeout(15000);
    const [detail, op] = await Promise.all([
      api.service(serviceId, signal),
      api.operation(operationId, signal),
    ]);
    setServices((xs) =>
      xs.some((x) => x.id === detail.id)
        ? xs.map((x) => (x.id === detail.id ? detail : x))
        : [...xs, detail],
    );
    setOperations((xs) => [
      ...xs.filter((x) => x.service_id !== detail.id),
      op,
    ]);
    go("Overview", () => {
      select(detail);
      setModal(null);
    });
  }
  async function decide(one: Proposal, yes: boolean) {
    setFormError("");
    if (demo) {
      const id = simulation.decideProposal(one.id, yes);
      if (yes && id) follow(id);
      else setModal(null);
      setToast(yes ? "Confirmed. It starts by itself." : "Declined.");
      return;
    }
    setBusy(true);
    try {
      const signal = AbortSignal.timeout(15000);
      if (yes) {
        const made = await api.confirm(one.id, one.digest, signal);
        polledProposals.refresh();
        setToast(
          `Confirmed. ${serviceName(one)} is a request now, like one of your own.`,
        );
        await followProposal(made.service_id, made.operation_id).catch(() =>
          setModal(null),
        );
      } else {
        await api.decline(one.id, signal);
        polledProposals.refresh();
        setModal(null);
        setToast("Declined. The agent can see that.");
      }
    } catch (e) {
      setFormError(e instanceof Error ? e.message : "It was not saved.");
    } finally {
      setBusy(false);
    }
  }
  function openArchive() {
    if (demo) return;
    api
      .archived(AbortSignal.timeout(15000))
      .then(setArchive)
      .catch(() => setToast("The archive could not be loaded."));
  }
  async function move(chosen: Service[], into: boolean) {
    setMoving(true);
    const ids = chosen.map((s) => s.id);
    /** Whoever has a service open that leaves the list goes to the first one that is still there. */
    const leave = (left: Service[]) => {
      if (!into || !ids.includes(selected || (service?.id ?? ""))) return;
      setTarget({ kind: "none" });
      setSelected(left[0]?.id ?? "");
      window.history.replaceState(
        null,
        "",
        location.pathname + location.search,
      );
    };
    try {
      if (demo)
        smoothly("page", () => {
          simulation.archive(ids, into);
          leave(services.filter((s) => !ids.includes(s.id)));
        });
      else {
        const signal = AbortSignal.timeout(15000);
        await api.archive(ids, into, signal);
        // An answer from before the move would bring them back for a moment.
        latestController.current?.abort();
        const [listed, kept] = await Promise.all([
          api.services(signal, offset),
          api.archived(signal),
        ]);
        smoothly("page", () => {
          setServices(listed);
          setArchive(kept);
          leave(listed);
        });
      }
      setToast(
        !into
          ? `${chosen[0].name} is back in the list.`
          : `${chosen.length === 1 ? `${chosen[0].name} is` : `${chosen.length} services are`} in the archive now. Nothing was erased.`,
      );
    } catch (e) {
      setToast(e instanceof Error ? e.message : "Nothing was moved.");
    } finally {
      setMoving(false);
    }
  }
  function copy(value: string) {
    // Without HTTPS a browser has no clipboard at all.
    Promise.resolve()
      .then(() => navigator.clipboard.writeText(value))
      .then(() => setToast("Copied to clipboard"))
      .catch(() => setToast("Clipboard unavailable"));
  }
  function copyView() {
    const view: ViewLink = {
      workspace,
      mode: "live",
      page: page as ViewLink["page"],
    };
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
      else if (target.kind === "proposal")
        sessionStorage.setItem(
          pendingViewKey,
          JSON.stringify({
            hash: `#proposal=${target.proposal}`,
            expires: Date.now() + 600000,
          }),
        );
      else sessionStorage.removeItem(pendingViewKey);
    } catch {
      /* Sign-in still works if the browser cannot retain a navigation preference. */
    }
  }
  /** The request of the visitor begins, and the page shows it. */
  function follow(id: string) {
    smoothly("page", () => {
      setTarget({ kind: "none" });
      setSelected(id);
      window.history.replaceState(
        null,
        "",
        location.pathname + location.search + "#service=" + id,
      );
      setSelectedOperation("");
      setModal(null);
      setNode(null);
      setTab("Overview");
      setReplayed("");
      setPlaying(false);
      setPage("Overview");
    });
  }
  function submitInDemo(draft: RequestDraft, broken?: Broken) {
    const chosen = services.find((s) => s.id === draft.database);
    const database = chosen ? { id: chosen.id, name: chosen.name } : null;
    if (modal === "new") {
      if (played.world.services.some((s) => s.name === draft.name)) {
        setFormError(
          `There is already a service called ${draft.name}. A name stays reserved, also after a deletion.`,
        );
        return;
      }
      follow(simulation.create({ ...draft, database }));
      setToast(
        "Request accepted. The platform looks for it every ten seconds.",
      );
    } else if (service) {
      const users = (service.used_by ?? []).map((app) => app.name);
      if (modal === "delete" && users.length) {
        // The real catalog says the same.
        setFormError(
          `${users.join(" and ")} ${users.length === 1 ? "uses" : "use"} this database. Disconnect it there first`,
        );
        return;
      }
      const may = modal === "delete" ? mayDelete : mayRelease;
      if (!may(service, currentOperation)) {
        // The platform can begin by itself while somebody still reads the dialog.
        setFormError(
          `A push to ${service.name} is being released right now. Try again when it is finished.`,
        );
        return;
      }
      if (modal === "release")
        simulation.release(
          service.id,
          earlier
            ? { versionOf: { id: earlier.id, generation: earlier.generation } }
            : { broken },
        );
      else if (modal === "database")
        simulation.chooseDatabase(service.id, database);
      else if (currentOperation && isCancellable(currentOperation))
        simulation.cancel(currentOperation.id);
      else simulation.remove(service.id);
      follow(service.id);
    }
  }
  function pushInDemo(id: string, everyPush: boolean, broken?: Broken) {
    if (everyPush) simulation.everyPush(id, true);
    simulation.push(id, broken);
    follow(id);
    setToast(
      everyPush
        ? "Pushed. This is all that a developer has to do."
        : "Pushed. It waits until you release it.",
    );
  }
  async function submit(draft: RequestDraft) {
    const { name, team, template, settings, database } = draft;
    if (!maySubmit(team)) return;
    setFormError("");
    if (demo) {
      submitInDemo(draft);
      return;
    }
    setBusy(true);
    const owner = identity();
    if (!owner) {
      setBusy(false);
      setFormError("Sign in before submitting.");
      return;
    }
    const body =
      modal === "new"
        ? {
            team,
            name,
            template,
            environment: "dev",
            // Every version of the API takes the platform's own web service in this form.
            ...(template === APPLICATION ? {} : { inputs: settings }),
            ...(database ? { database } : {}),
          }
        : modal === "database"
          ? { expected_generation: service?.generation, database }
          : modal === "release"
            ? {
                expected_generation: service?.generation,
                ...(earlier ? { version_of: earlier.id } : {}),
              }
            : undefined;
    const p = pending ?? {
      owner,
      key: crypto.randomUUID(),
      label: modal === "new" ? name : (service?.name ?? ""),
      method:
        modal === "delete" ? "DELETE" : modal === "database" ? "PUT" : "POST",
      path:
        modal === "new"
          ? "/v1/services"
          : modal === "database"
            ? `/v1/services/${service?.id}/database`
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
      // After a clear no, there is nothing to repeat. The form opens again with what was entered.
      if (wasRefused(e)) {
        clearPending();
        setPending(null);
      }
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
    smoothly("page", () => {
      setPending(null);
      setModal(null);
      setPage("Overview");
    });
    setToast(
      modal === "delete"
        ? "Deletion saved. The status here shows when it starts and ends."
        : modal === "database"
          ? "Saved. The running version is started once more with its new setting."
          : modal === "release"
            ? "Release saved. The status here shows when it starts and ends."
            : "Request accepted. Deployment is not yet confirmed.",
    );
    try {
      if (
        typeof accepted.service_id === "string" &&
        typeof accepted.operation_id === "string"
      ) {
        const signal = AbortSignal.timeout(15000);
        const [detail, op] = await Promise.all([
          api.service(accepted.service_id, signal),
          api.operation(accepted.operation_id, signal),
        ]);
        setServices((xs) =>
          xs.some((x) => x.id === detail.id)
            ? xs.map((x) => (x.id === detail.id ? detail : x))
            : [...xs, detail],
        );
        setOperations((xs) => [
          ...xs.filter((x) => x.service_id !== detail.id),
          op,
        ]);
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

  const openJourney = (s: Service) => go("Overview", () => select(s));
  const openStep = (index: number | null, view = "Overview") => {
    setNode(index);
    setTab(view);
  };
  const openEvidence = () => go("Overview", () => openStep(null, "Evidence"));
  const inspect = (o: Operation) =>
    go("Overview", () => {
      setSelectedOperation(o.id);
      openStep(null);
    });
  // The strip at the top says everything about the demo.
  const notice = demo ? null : (
    <p className={"notice" + (error ? " warning" : "")}>
      {error ? (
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
            : services.some((s) => s.health_check)
              ? "Web services are asked for their health automatically."
              : "Catalog connectivity does not establish current workload health."}
        </>
      )}{" "}
      <button className="link" onClick={() => setModal("account")}>
        Your account
      </button>
    </p>
  );
  const stage = run && stageAt(run, played.now).stage;
  const latestOf = (id: string) => {
    const one = services.find((s) => s.id === id);
    return {
      one,
      request:
        operations.find(
          (o) => o.service_id === id && o.generation === one?.generation,
        ) ?? null,
    };
  };
  function startOver() {
    go("Overview", () => {
      simulation.startOver();
      setSelected("");
      setSelectedOperation("");
      setReplayed("");
      setPlaying(false);
      setNode(null);
      setTab("Overview");
      setModal(null);
    });
    setToast("The demo starts from the beginning.");
  }
  const renderHistory = () => (
    <OperationHistory
      services={services}
      service={service}
      page={historyPage}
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
              ? "steps so far"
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
              smoothly("page", () => {
                if (e.node !== null) setNode(e.node);
                setTab("Activity");
                if (page === "Activity") setPage("Overview");
              });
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
  const existing = services.filter(
    (s) => !isGone(requests.find((o) => o.service_id === s.id) ?? null),
  );
  const gone = services.length - existing.length;
  const numbers: {
    value: number;
    label: string;
    note: string;
    /** Something that somebody should look at. */
    alarm?: boolean;
    onOpen: () => void;
  }[] = [
    {
      value: existing.length,
      label: existing.length === 1 ? "Service" : "Services",
      note: gone ? `${gone} deleted` : "In your teams",
      onOpen: () => go("Services"),
    },
    {
      value: existing.filter(seemsHealthy).length,
      label: "Healthy",
      note: "At the last check",
      onOpen: () => go("Services"),
    },
    {
      value: count("operator"),
      label: "Waiting to start",
      note: "Saved for later",
      onOpen: () => {
        setRequestFilter("operator");
        go("Requests");
      },
    },
    {
      value: count("attention"),
      label: count("attention") === 1 ? "Needs attention" : "Need attention",
      note: "Failed or unclear",
      alarm: true,
      onOpen: () => {
        setRequestFilter("attention");
        go("Requests");
      },
    },
  ];

  if (!demo && !connected)
    return (
      <Login
        arriving={arriving}
        message={
          error ||
          (arriving
            ? ""
            : target.kind === "proposal"
              ? "An agent asks for something. Sign in to see what it is and to decide."
              : requestedView
                ? "Sign in to open this link. It shows only what your team may see."
                : "")
        }
        onSignIn={() => {
          rememberDestination();
          return authenticate(true);
        }}
      />
    );
  return (
    <div className="app" data-page={page.toLowerCase()}>
      <a className="skip" href="#main">
        Skip to content
      </a>
      {demo && (
        <DemoStrip speed={played.world.clock.speed} onStartOver={startOver} />
      )}
      <TopBar
        page={page}
        open={mobile}
        demo={demo}
        account={
          demo ? null : recorded ? "Retained AWS, read only" : accountLabel()
        }
        theme={theme}
        mayCreate={mayCreate}
        docs={!!source}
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
        onTheme={toggleTheme}
        onAccount={() => setModal("account")}
        onNew={openForm}
      />
      <main id="main" key={contentPage ?? "linked"}>
        {demo && contentPage === "Overview" && played.world.guide && (
          <DemoGuide
            played={played}
            run={run}
            mayChange={(kind, id) => {
              const { one, request } = latestOf(id);
              return (
                !!one &&
                (kind === "delete" ? mayDelete : mayRelease)(one, request)
              );
            }}
            onNew={openForm}
            onPlan={() => setModal("plan")}
            onOpen={(id) => {
              const { one } = latestOf(id);
              if (one) select(one);
              setModal("browser");
            }}
            onPush={(id) => {
              const { one } = latestOf(id);
              if (one) select(one);
              setModal("push");
            }}
            onChange={(kind, id) => {
              const { one } = latestOf(id);
              if (one) openChange(kind, one);
            }}
            onProposal={(id) => {
              const one = proposals.find((p) => p.id === id);
              if (one) openProposal(one);
            }}
            onStartOver={startOver}
          />
        )}
        {contentPage === "Overview" && (
          <AgentAsks
            proposals={proposals}
            templates={templates}
            onOpen={openProposal}
          />
        )}
        {contentPage === "Overview" &&
          (services.length > 0 || !!spending?.items.length) && (
            <div className="numbers" role="group" aria-label="All services">
              {numbers.map((n) => (
                <button
                  key={n.label}
                  className={n.alarm && n.value ? "calls" : undefined}
                  onClick={n.onOpen}
                >
                  <strong key={n.value}>{n.value}</strong>
                  <span>{n.label}</span>
                  <small>{n.note}</small>
                </button>
              ))}
              {spending && (
                <button onClick={() => go("Spending")}>
                  <strong>
                    <Counting
                      spending={spending}
                      of={(now) =>
                        inMonth(
                          spending.items,
                          months(spending.items, now)[0],
                          now,
                        ).reduce((sum, { dollars }) => sum + dollars, 0)
                      }
                    />
                  </strong>
                  <span>Spent this month</span>
                  <small>
                    {pace(spending.items)
                      ? `${price(pace(spending.items))} in a whole month`
                      : "Nothing is running right now"}
                  </small>
                </button>
              )}
            </div>
          )}
        {contentPage === "Overview" ? (
          <Journey
            service={service}
            services={services}
            operation={operation}
            status={status}
            sentence={
              service
                ? requestSentence(
                    operation,
                    states,
                    titles,
                    reason,
                    isApplication(service.template),
                  )
                : leads.Overview
            }
            note={
              run && (
                <>
                  <Ticker
                    run={run}
                    played={played}
                    shown={replay ? log[cursor] : undefined}
                  />
                  {waiting && !replay && !historical && (
                    <PushNote run={run} played={played} waiting={waiting} />
                  )}
                </>
              )
            }
            action={
              run &&
              !replay &&
              !historical && (
                <NextAction
                  run={run}
                  played={played}
                  waiting={waiting}
                  onPlan={() => setModal("plan")}
                  onOpen={() => setModal("browser")}
                  onPush={() => setModal("push")}
                  onRelease={() => service && openChange("release", service)}
                />
              )
            }
            titles={titles}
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
              run && isOver(stage!) && log.length > 2
                ? {
                    open: replay,
                    playing,
                    cursor,
                    events: log.map((entry) => ({
                      title: clockOf(entry.time - run.request.accepted),
                    })),
                    onToggle: () => {
                      setReplayed(replay ? "" : run.request.id);
                      setPlaying(!replay);
                      setCursor(0);
                      setNode(null);
                    },
                    onPlay: () => {
                      if (!playing && cursor === log.length - 1) setCursor(0);
                      setPlaying((x) => !x);
                    },
                    onSeek: (next) => {
                      setCursor(next);
                      setPlaying(false);
                    },
                  }
                : null
            }
            copyable={demo ? null : !targetBlocked}
            linkCommits={!demo}
            onService={(s) => smoothly("page", () => select(s))}
            onStep={(i) => openStep(i, tab)}
            onCopy={copyView}
            onRelease={
              service && !historical && mayRelease(service, currentOperation)
                ? () => openChange("release", service)
                : null
            }
            onDelete={
              service && !historical && mayDelete(service, currentOperation)
                ? () => openChange("delete", service)
                : null
            }
            onGoBack={
              service &&
              operation &&
              historical &&
              canComeBack(operation) &&
              operation.id !==
                runningVersion([
                  ...(historyPage?.items ?? []),
                  ...(currentOperation ? [currentOperation] : []),
                ]) &&
              mayRelease(service, currentOperation)
                ? () => openChange("release", service, operation)
                : null
            }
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
            <StepDetails
              step={node}
              number={visibleNodes.indexOf(node) + 1}
              title={current.title}
              system={current.system}
              description={current.description}
              condition={current.condition}
              tab={tab}
              events={activeEvents}
              operation={operation}
              demo={demo}
              evidence={evidence}
              outputs={outputs}
              artifacts={artifacts}
              repository={source}
              onTab={setTab}
              onOpen={demo ? () => setModal("browser") : undefined}
            />
          </Journey>
        ) : (
          <header className="page-heading">
            <div>
              <h1 tabIndex={-1}>
                {page === "Overview" ? "Your developer workspace" : page}
              </h1>
              <p className="lead">{leads[page]}</p>
              {notice}
            </div>
            {!demo && (
              <div className="heading-actions">
                <button disabled={targetBlocked} onClick={copyView}>
                  Copy view link
                </button>
              </div>
            )}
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
                {loading || history.loading || (!demo && !observed)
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
              {run && (
                <LiveRun
                  run={run}
                  at={moment}
                  log={replay ? log.slice(0, cursor + 1) : log}
                  active={!replay && stage === "working"}
                  onStop={
                    !replay && canStop(run, played.now)
                      ? () => simulation.stop(run.request.id)
                      : null
                  }
                />
              )}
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
                    {requests.slice(0, 5).map((o) => {
                      const s = services.find((x) => x.id === o.service_id);
                      const st = operationStatus(o);
                      return (
                        <button
                          className="event"
                          key={o.id}
                          onClick={() =>
                            smoothly("page", () => {
                              if (s) select(s);
                              setNode(null);
                            })
                          }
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
                    {!requests.length && (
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
                operations={requests}
                selected={service?.id}
                recorded={recorded}
                demo={demo}
                connected={connected}
                mayCreate={mayCreate}
                error={error}
                templates={templates}
                spending={spending}
                archive={
                  recorded || !(demo || connected)
                    ? undefined
                    : {
                        services: archived,
                        requests: currentRequests(archived ?? [], operations),
                        busy: moving,
                        may: mayAsk,
                        onOpen: openArchive,
                        onMove: move,
                      }
                }
                statesFor={(s, o) => {
                  const shown = runOf(o);
                  const all = shown
                    ? statesAt(shown, played.now)
                    : project(o, s.template);
                  return shownSteps(o?.kind, s.template).map(
                    (step) => all[step],
                  );
                }}
                mayRelease={mayRelease}
                mayDelete={mayDelete}
                onOpen={openJourney}
                onNew={openForm}
                onRelease={(s) => openChange("release", s)}
                onDelete={(s) => openChange("delete", s)}
                onConnect={() => setModal("account")}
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
                  kind={templateTitle(service.template, templates)}
                  starts={startsOf(service.template)}
                  spending={spending}
                  outputs={currentOutputs(
                    service,
                    currentOperation,
                    currentEvidence.value,
                  )}
                  evidence={currentEvidence.value}
                  loading={currentEvidence.loading}
                  error={currentEvidence.error}
                  canChange={mayChange}
                  switching={switching}
                  demo={demo}
                  now={demo ? played.now : undefined}
                  onOpen={demo ? () => setModal("browser") : undefined}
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
                  onRequest={() =>
                    go("Overview", () => {
                      setSelectedOperation("");
                      openStep(null);
                    })
                  }
                  onEvidence={() => {
                    setSelectedOperation("");
                    openEvidence();
                  }}
                  onEveryPush={(enabled) => releaseEveryPush(service, enabled)}
                  onDatabase={() => openChange("database", service)}
                  onPush={
                    demo && isOwnApp(service.template) && service.health_check
                      ? () => setModal("push")
                      : undefined
                  }
                  onRelease={() => openChange("release", service)}
                  onDelete={() => openChange("delete", service)}
                />
              )}
            </>
          )}
          {contentPage === "Spending" && (
            <SpendingPage
              spending={spending}
              missing={
                recorded
                  ? "This catalog is a record. Nothing in it costs anything any more."
                  : asked.failed
                    ? "The costs could not be loaded. The next try follows in a moment."
                    : "Loading what each service costs…"
              }
              templates={templates}
              services={services}
              onOpen={(s) => go("Services", () => select(s))}
            />
          )}
          {contentPage === "Requests" && (
            <>
              <ProposalList
                proposals={proposals}
                templates={templates}
                onOpen={openProposal}
              />
              <ObservedRequests
                services={services}
                operations={requests}
                filter={requestFilter}
                onFilter={setRequestFilter}
                onSelect={openJourney}
                demo={demo}
              />
              {renderHistory()}
              <OperationComparison
                key={service?.id ?? "none"}
                service={service}
                page={historyPage}
                loading={history.loading}
                error={history.error}
                active={demo || connected}
                proofOf={
                  demo
                    ? (o) => {
                        const one = runOf(o);
                        return one ? evidenceAt(one, played.now) : null;
                      }
                    : undefined
                }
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
              key={`${service?.id ?? ""}:${operation?.id ?? ""}`}
              services={services}
              service={service}
              operation={operation}
              evidence={evidence.value}
              history={workflowEvents.value}
              demo={demo}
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
          {contentPage === "Documentation" && source && (
            <ul className="guides">
              {guides.map(([title, text, path]) => (
                <li key={title}>
                  <a
                    href={
                      source +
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
              ? "Made up by the demo, nothing exists on AWS"
              : "Catalog snapshot, current health is separate"}
          </span>
          <span>
            Built by <a href={maker.link}>{maker.name}</a>
          </span>
          {source && (
            <a href={source} target="_blank" rel="noreferrer">
              View source <ArrowUpRight size={14} />
            </a>
          )}
        </footer>
      </main>
      <Farewell open={!!toast}>{toast && <Toast>{toast}</Toast>}</Farewell>
      <Farewell open={modal !== null}>
        {modal === "search" && (
          <Modal title="Jump to your workspace" onClose={() => setModal(null)}>
            <CommandPalette
              commands={navigationCommands(services, [
                ...operations,
                ...(historyPage?.items ?? []),
              ]).filter((c) => source || c.page !== "Documentation")}
              onSelect={(command) => {
                const destination = services.find(
                  (s) => s.id === command.service,
                );
                if (command.service && !destination) return;
                go(command.page, () => {
                  if (destination) {
                    select(destination);
                    if (command.operation)
                      setSelectedOperation(command.operation);
                    setNode(null);
                    setTab("Overview");
                  }
                  setModal(null);
                });
              }}
            />
          </Modal>
        )}
        {modal === "account" && (
          <Modal title={accountLabel()} onClose={() => setModal(null)}>
            <div className="account">
              {teams.length ? (
                <dl className="facts">
                  {teams.map((t) => (
                    <div key={t.slug}>
                      <dt>{t.slug}</dt>
                      <dd>
                        {t.role === "writer"
                          ? "You may create, release and delete"
                          : "You may look, but not change anything"}
                      </dd>
                    </div>
                  ))}
                </dl>
              ) : (
                <p className="muted">
                  {loading
                    ? "Your teams are being loaded."
                    : "You are not a member of a team yet."}
                </p>
              )}
              {available.length > 1 && (
                <div>
                  <h3>Which catalog</h3>
                  <div
                    className="workspace-choices"
                    role="group"
                    aria-label="Catalog workspace"
                  >
                    {available.map((choice) => (
                      <button
                        key={choice}
                        className={workspace === choice ? "chosen" : ""}
                        disabled={busy || workspace === choice}
                        onClick={() => {
                          if (!busy) onWorkspaceChange(choice);
                        }}
                      >
                        {choice === "aws"
                          ? "Retained AWS · Read only"
                          : "Local development"}
                      </button>
                    ))}
                  </div>
                  <p className="small muted">
                    Another catalog has its own services, history and evidence.
                    A request that you have sent stays saved.
                  </p>
                </div>
              )}
              {agents && (
                <div>
                  <h3>Coding agents</h3>
                  <label className="switch agents-switch">
                    <input
                      type="checkbox"
                      role="switch"
                      checked={agents.allowed}
                      disabled={switching}
                      onChange={(e) => void switchAgents(e.target.checked)}
                    />
                    <span>
                      <strong>Agents may work for you</strong>
                      <small>
                        They see what you see and propose changes. You decide
                        about each one. Switched off, all of them stop at once.
                      </small>
                    </span>
                  </label>
                  <dl className="facts agent-address">
                    {[
                      ["Address", agents.address],
                      ["Client ID", agents.client_id],
                    ].map(([label, value]) => (
                      <div key={label}>
                        <dt>{label}</dt>
                        <dd>
                          <code>{value}</code>
                          <button className="link" onClick={() => copy(value)}>
                            Copy
                          </button>
                        </dd>
                      </div>
                    ))}
                  </dl>
                  {source && (
                    <p className="small">
                      <a
                        className="link"
                        href={source + "/blob/main/docs/CODING_AGENTS.md"}
                        target="_blank"
                        rel="noreferrer"
                      >
                        How to connect one <ArrowUpRight size={13} />
                      </a>
                    </p>
                  )}
                </div>
              )}
              <p className="small muted">
                Your session stays in the memory of this page. After a reload
                you sign in again.
              </p>
              <div className="modal-actions">
                <a className="link" href={demoPath}>
                  Open the demo
                </a>
                <button onClick={() => void signOut()}>
                  <LogOut size={16} />
                  Sign out
                </button>
              </div>
            </div>
          </Modal>
        )}
        {modal === "plan" && run && (
          <PlanDialog
            run={run}
            template={templates.find((t) => t.name === run.service.template)!}
            onApprove={() => {
              simulation.approve(run.request.id);
              setModal(null);
            }}
            onRefuse={() => {
              simulation.refuse(run.request.id);
              setModal(null);
            }}
            onClose={() => setModal(null)}
          />
        )}
        {modal === "browser" && playedService && (
          <DemoBrowser
            played={played}
            service={playedService}
            onClose={() => setModal(null)}
          />
        )}
        {modal === "push" && playedService && (
          <PushDialog
            service={playedService}
            onClose={() => setModal(null)}
            onPush={(everyPush, broken) =>
              pushInDemo(playedService.id, everyPush, broken)
            }
          />
        )}
        {modal === "proposal" && proposal && (
          <ProposalDialog
            key={proposal.id}
            proposal={proposal}
            template={templates.find(
              (t) => t.name === proposal.request.template,
            )}
            repository={
              services.find((s) => s.id === proposal.service_id)?.source
                ?.repository
            }
            starts={startsOf(
              proposal.request.template ??
                services.find((s) => s.id === proposal.service_id)?.template,
            )}
            demo={demo}
            busy={busy}
            error={formError}
            allowed={demo || mayWrite(proposal.team, teams)}
            onClose={() => {
              setModal(null);
              setAsking("");
            }}
            onDecide={(yes) => void decide(proposal, yes)}
            onFollow={
              proposal.operation_id
                ? () => {
                    const made = services.find(
                      (s) =>
                        s.id === proposal.service_id ||
                        s.name === serviceName(proposal),
                    );
                    if (made)
                      go("Overview", () => {
                        select(made);
                        setModal(null);
                      });
                    else setToast("Its service is not in the list any more.");
                  }
                : undefined
            }
          />
        )}
        {modal === "release" && !pending && service && (
          <ReleaseDialog
            service={service}
            earlier={earlier}
            pushed={waiting?.push.commit}
            starts={startsOf(service.template)}
            demo={demo}
            busy={busy}
            error={formError}
            allowed={maySubmit(service.team)}
            onClose={() => setModal(null)}
            onRelease={(broken) =>
              demo
                ? submitInDemo(unchanged(service), broken)
                : submit(unchanged(service))
            }
          />
        )}
        {modal === "database" && !pending && service && (
          <DatabaseDialog
            service={service}
            databases={readyDatabases(services, service.team)}
            demo={demo}
            busy={busy}
            error={formError}
            allowed={maySubmit(service.team)}
            onClose={() => setModal(null)}
            onNew={openForm}
            onChoose={(database) => submit({ ...unchanged(service), database })}
          />
        )}
        {modal === "delete" && !pending && service && (
          <DeleteDialog
            service={service}
            unstarted={isCancellable(currentOperation)}
            template={templates.find((t) => t.name === service.template)}
            demo={demo}
            busy={busy}
            error={formError}
            allowed={maySubmit(service.team)}
            onClose={() => setModal(null)}
            onDelete={() => submit(unchanged(service))}
          />
        )}
        {(modal === "new" ||
          ((modal === "release" ||
            modal === "delete" ||
            modal === "database") &&
            pending)) && (
          <RequestDialog
            kind={modal}
            demo={demo}
            templates={templates}
            teams={teams.filter((t) => t.role === "writer").map((t) => t.slug)}
            pending={pending}
            busy={busy}
            error={formError}
            suggestion={demo ? freeName(played.world.services) : ""}
            databases={teams.flatMap((t) => readyDatabases(services, t.slug))}
            maySubmit={maySubmit}
            onClose={() => setModal(null)}
            onSubmit={submit}
          />
        )}
      </Farewell>
    </div>
  );
}
