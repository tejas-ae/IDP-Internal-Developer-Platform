import {
  answered,
  created,
  owned,
  ownApp,
  removed,
  terraformRuns,
  withDatabase,
} from "../facts";
import { isApplication, isOwnApp, templateResources } from "../templates";
import type { Broken, DemoRequest, DemoService } from "./world";

/**
 * What the platform does for each kind of request, in its real order and with its real words.
 *
 * The seconds are those of recorded runs on AWS. A kind that has not run there yet gets an estimate, and the page
 * says so.
 */
type Line = [at: number, who: string, text: string];
export type Scene = {
  /** What is written first. Without another name, it is what the platform's own program prints. */
  say: string;
  who?: string;
  seconds: number;
  /** The step of the journey that is at work. */
  node: number;
  /** The same moment in the words of the catalog. */
  step: string;
  /** When in the scene, from 0 to 1, who says something, and what. */
  lines?: Line[];
  /** Which parts of the infrastructure this scene works on, and when in the scene, from 0 to 1. */
  parts?: [part: string, from: number, to: number][];
  /** From this moment of the scene on, the address answers with this version, or it no longer answers. */
  answers?: [at: number, on: boolean];
  /** Somebody has to read and approve the plan before this scene begins. */
  gate?: boolean;
  /** The platform can continue here after it was stopped. Earlier, it would refuse. */
  resumes?: boolean;
};
export type Part = {
  id: string;
  where: "GitHub" | "AWS account" | "Cluster" | "Internet";
  name: string;
  note: string;
};

/** The program looks for new requests every ten seconds, so one waits five seconds on average. */
export const PICKUP = 5;

/** Numbers that look like real ones and are the same every time. They name nothing that exists. */
export function madeUp(seed: string, length: number) {
  let state = 2166136261;
  const next = (value: number) => {
    state = Math.imul(state ^ value, 16777619) >>> 0;
    return state;
  };
  for (const letter of seed) next(letter.charCodeAt(0));
  let text = "";
  for (let i = 0; text.length < length; i++)
    text += next(i + 1)
      .toString(16)
      .padStart(8, "0");
  return text.slice(0, length);
}
/** The version whose image runs because of a request. After going back, it is older than the request. */
export const commitOf = (
  service: DemoService,
  { commit, generation, versionOf }: DemoRequest,
) =>
  commit ??
  madeUp(`commit ${service.id} ${versionOf?.generation ?? generation}`, 40);
/** The same commit is always the same image. */
export const digestOf = (service: DemoService, request: DemoRequest) =>
  "sha256:" + madeUp(`image ${service.id} ${commitOf(service, request)}`, 64);
/** Every change has a line of its own in Git, also the way back. */
export const revisionOf = (service: DemoService, request: DemoRequest) =>
  madeUp(`git ${service.id} ${request.generation}`, 40);
/** Names under .example belong to nobody, so no link of the demo leads to a real machine. */
export const addressOf = (service: DemoService) =>
  `http://${service.name}.demo.example`;

const own = (service: DemoService) => isOwnApp(service.template);
const path = (service: DemoService) => `${service.settings.health_path ?? "/"}`;

/** From the accepted request to the service that answers. */
function createWeb(service: DemoService, request: DemoRequest): Scene[] {
  const brought = own(service);
  const [tryOut, ...rest] = brought
    ? ownApp.created
    : [0, ...created.steps.map((step) => step.seconds)];
  const [infrastructure, publisher, image, deployment, balancer, check] = rest;
  const workflow = 15;
  const commit = commitOf(service, request).slice(0, 7);
  return [
    ...(brought ? [tryItOut(service, request, tryOut)] : []),
    {
      say: "Preparing the infrastructure and starting its workflow",
      seconds: workflow,
      node: 1,
      step: "preparing",
      lines: [
        [0.3, "Temporal", "Workflow started. It remembers every step"],
        [0.75, "Temporal", "A worker has taken over this request"],
      ],
    },
    {
      who: "Terraform",
      say: "Runner role: 4 to add, 0 to change, 0 to destroy",
      seconds: infrastructure - workflow,
      node: 2,
      step: "provisioning",
      lines: [
        [0.2, "AWS", "Runner role created. It reaches this service only"],
        [0.31, "Cluster", "Runner Job started in a namespace of its own"],
        [0.44, "Terraform", "Image repository: 1 to add, 0 to change"],
        [0.72, "AWS", "Image repository created"],
        [0.93, "Terraform", "Compared once more: no changes"],
      ],
      parts: [
        ["runner", 0.03, 0.2],
        ["namespace", 0.22, 0.31],
        ["repository", 0.46, 0.72],
      ],
    },
    {
      say: "Connecting the publisher",
      seconds: publisher,
      node: 2,
      step: "waiting_deployment",
      lines: [
        [0.15, "Terraform", "Publisher role: 3 to add, 0 to change"],
        [0.6, "AWS", "Publisher role created. It can only push images here"],
        [0.88, "GitHub", "Knows the name of the role. No AWS key is stored"],
      ],
      parts: [["publisher", 0.2, 0.6]],
    },
    {
      say: brought
        ? "Publishing the tested image on GitHub"
        : "Building and publishing the image on GitHub",
      seconds: image,
      node: brought ? 4 : 3,
      step: "waiting_deployment",
      lines: brought
        ? [
            [0.1, "GitHub", "Reads the image as a file and never starts it"],
            [0.35, "AWS", "Signed in without a stored key"],
            [0.6, "GitHub", "The checksum is the one from the test run"],
            [0.85, "GitHub", `Pushed ${short(digestOf(service, request))}`],
            [0.95, "API", "The proof matches the request"],
          ]
        : [
            [0.04, "GitHub", `Run started from commit ${commit}`],
            [0.24, "GitHub", "Image built and tried out"],
            [0.5, "AWS", "Signed in without a stored key"],
            [0.66, "Check", "Six forbidden things tried, AWS refused all six"],
            [0.84, "GitHub", `Pushed ${short(digestOf(service, request))}`],
            [0.95, "API", "The proof matches the request"],
          ],
      parts: brought ? [] : [["build", 0.04, 0.84]],
    },
    ...(request.database ? [openDatabase(request)] : []),
    {
      say: "Deploying it with Argo CD",
      seconds: deployment,
      node: 4,
      step: "waiting_deployment",
      lines: [
        [
          0.1,
          "Git",
          `The branch says: run ${short(digestOf(service, request))}`,
        ],
        [0.3, "Argo CD", "In sync with Git"],
        [0.5, "Cluster", "Pod started as an ordinary user"],
        [0.85, "Cluster", "Pod is ready"],
      ],
      parts: [
        ["branch", 0.02, 0.1],
        ["app", 0.12, 0.3],
        ["policy", 0.3, 0.45],
        ["pod", 0.32, 0.85],
      ],
    },
    {
      say: "Creating the load balancer. This is the longest step",
      seconds: balancer,
      node: 4,
      step: "waiting_deployment",
      resumes: true,
      lines: [
        [0.02, "Terraform", "Load balancer: 8 to add, 0 to change"],
        [0.08, "AWS", "Firewall rules and target groups created"],
        [0.24, "Terraform", "aws_lb.public: still creating"],
        [0.4, "Terraform", "aws_lb.public: still creating"],
        [0.56, "Terraform", "aws_lb.public: still creating"],
        [0.72, "Terraform", "aws_lb.public: still creating"],
        [0.84, "AWS", "Load balancer created"],
        [0.9, "Cluster", "Target binding: the load balancer knows the Pod"],
        [0.97, "AWS", "The Pod answers and gets requests from now on"],
      ],
      parts: [
        ["balancer", 0.03, 0.86],
        ["binding", 0.87, 0.9],
      ],
    },
    finalCheck(service, request, check, [0.1, true]),
  ];
}

/** Foreign code answers once in a place without any access to the cloud. Only then is something created. */
function tryItOut(
  service: DemoService,
  request: DemoRequest,
  seconds: number,
): Scene {
  const broken = request.broken === "early";
  const commit = commitOf(service, request).slice(0, 7);
  const lines: Line[] = [
    [0.03, "GitHub", `Commit ${commit} of ${service.settings.repository}`],
    [0.14, "GitHub", "This job has no secret and cannot reach AWS"],
    [0.58, "GitHub", "Image built. The app starts once, with its limits"],
    [0.82, "Check", `GET ${path(service)} answered ${broken ? 500 : 200}`],
  ];
  if (!broken)
    lines.push([0.93, "GitHub", "Checksum of the tested image recorded"]);
  return {
    say: "Building the commit and trying it out on GitHub",
    seconds,
    node: 3,
    step: "building",
    lines,
    parts: [["build", 0.03, 0.93]],
  };
}
function finalCheck(
  service: DemoService,
  request: DemoRequest,
  seconds: number,
  answers?: Scene["answers"],
): Scene {
  const version = commitOf(service, request).slice(0, 7);
  return {
    say: "Checking the public address and recording the result",
    seconds,
    node: 5,
    step: "verifying_endpoint",
    resumes: true,
    lines: [
      [
        0.2,
        "Check",
        own(service)
          ? `GET ${path(service)} answered 200`
          : `GET / answered 200: generation ${request.generation}, version ${version}`,
      ],
      [0.5, "Check", "The image that runs is the one that was built"],
      [0.85, "API", "Result recorded"],
    ],
    parts: [["address", 0, 0.2]],
    answers,
  };
}

/** Why a version did not stay, in the words of the platform. */
export const brokenReason = (service: DemoService, broken?: Broken) =>
  own(service)
    ? `GET ${path(service)} answered 500${broken === "late" ? " in the cluster" : ""}. It has to answer 200.`
    : "The build on GitHub failed.";

/** Its own user and its own database, on a server that several apps share. */
function openDatabase({ database, kind }: DemoRequest): Scene {
  const server = database!.name;
  const lines: Line[] = [
    [0.3, "Cluster", "A way to the database opens for this moment only"],
    [0.55, server, "User and database made. No other app gets in"],
    [0.7, server, "The new user has signed in once, encrypted"],
    [0.85, "Cluster", "Address and password are in a Secret of this app"],
  ];
  // An app that is new gets its first line in Git in the next step.
  const running = kind === "release";
  if (running)
    lines.push([0.95, "Git", "The branch names this Secret, not the password"]);
  return {
    say: "Giving the app a user and a database of its own",
    seconds: withDatabase.connected[1],
    node: running ? 3 : 4,
    step: "waiting_deployment",
    lines,
    parts: running ? [["branch", 0.9, 0.95]] : [],
  };
}
/** Its image was built and tested when it went online the first time, and it is still in the registry. */
function bringBack(service: DemoService, request: DemoRequest): Scene[] {
  const { database, trigger } = request;
  const { connected, ended } = withDatabase;
  const [compare, git, replace, check] = database
    ? connected
    : database === null
      ? ended
      : trigger
        ? ownApp.cameBack
        : ownApp.broughtBack;
  const digest = short(digestOf(service, request));
  const [write, ...rest] = replaceVersion(service, request, digest, [
    git,
    replace,
    check,
  ]);
  if (database === null)
    rest
      .at(-1)!
      .lines!.push([
        0.95,
        "Platform",
        "Its user is locked now. The data stays there",
      ]);
  return [
    {
      say: "Checking that the service is still the one from the records",
      seconds: compare,
      node: 1,
      step: "preparing",
      lines: [
        [
          0.4,
          "AWS",
          "Repository, roles and load balancer are the recorded ones",
        ],
        [0.8, "AWS", `${digest} is still there, so nothing is built`],
      ],
    },
    database ? openDatabase(request) : write,
    ...rest,
  ];
}
const writeVersion = (
  service: DemoService,
  digest: string,
  seconds: number,
): Scene => ({
  say: "Writing the new version to Git",
  seconds,
  node: own(service) ? 4 : 3,
  step: "waiting_deployment",
  resumes: true,
  lines: [[0.4, "Git", `The branch says: run ${digest}`]],
  parts: [["branch", 0.05, 0.4]],
});
/** It passed its test run, and only here it does not work. Nobody is ever sent to it. */
const failToReplace = (service: DemoService, seconds: number): Scene => ({
  say: "Replacing the running version with Argo CD",
  seconds,
  node: 4,
  step: "waiting_deployment",
  resumes: true,
  lines: [
    [0.03, "Argo CD", "In sync with Git"],
    [0.06, "Cluster", "A new Pod starts next to the old one"],
    [
      0.25,
      "Cluster",
      `GET ${path(service)} answered 500. The old Pod still answers`,
    ],
    [0.6, "Cluster", "Not healthy yet. It has two minutes for that"],
    [0.96, "Cluster", "The two minutes are over"],
  ],
  parts: [
    ["app", 0.01, 0.03],
    ["pod", 0.05, 0.98],
  ],
});
/** From the new line in Git to the recorded result. The old version answers until the new one is ready. */
function replaceVersion(
  service: DemoService,
  request: DemoRequest,
  digest: string,
  [git, replace, check]: number[],
): Scene[] {
  return [
    writeVersion(service, digest, git),
    {
      say: "Replacing the running version with Argo CD",
      seconds: replace,
      node: 4,
      step: "waiting_deployment",
      resumes: true,
      lines: [
        [0.15, "Argo CD", "In sync with Git"],
        [0.3, "Cluster", "A new Pod starts next to the old one"],
        [0.7, "Cluster", "The new Pod is ready. The old one still answers"],
        [0.9, "AWS", "The load balancer has moved to the new Pod"],
      ],
      parts: [
        ["app", 0.02, 0.15],
        ["pod", 0.2, 0.7],
        ["address", 0.7, 0.9],
      ],
      answers: [0.9, true],
    },
    { ...finalCheck(service, request, check), parts: [] },
  ];
}

function releaseWeb(service: DemoService, request: DemoRequest): Scene[] {
  if (request.versionOf) return bringBack(service, request);
  const { broken } = request;
  const brought = own(service);
  const [tryOut, compare, image, git, replace, check] = !brought
    ? [0, ...answered.steps]
    : broken === "late"
      ? ownApp.takenBack
      : ownApp.released;
  const commit = commitOf(service, request).slice(0, 7);
  const digest = short(digestOf(service, request));
  if (broken === "early" && brought)
    return [tryItOut(service, request, tryOut)];
  const comparing: Scene = {
    say: "Checking that the service is still the one from the records",
    seconds: compare,
    node: 1,
    step: "preparing",
    lines: [
      [0.4, "AWS", "Repository, roles and load balancer are the recorded ones"],
    ],
  };
  const started: Line = [0.05, "GitHub", `Run started from commit ${commit}`];
  if (broken === "early")
    return [
      comparing,
      {
        say: "Building and publishing the image on GitHub",
        seconds: answered.closed - PICKUP - compare,
        node: 3,
        step: "waiting_deployment",
        lines: [
          started,
          [0.8, "GitHub", "The build failed"],
          [0.95, "Platform", "Nothing was written to Git, so nothing changes"],
        ],
        parts: [["build", 0.05, 0.8]],
      },
    ];
  const building: Scene = {
    say: brought
      ? "Publishing the tested image on GitHub"
      : "Building and publishing the image on GitHub",
    seconds: image,
    node: brought ? 4 : 3,
    step: "waiting_deployment",
    lines: [
      brought
        ? [0.05, "GitHub", "Reads the image as a file and never starts it"]
        : started,
      brought
        ? [0.35, "GitHub", "The checksum is the one from the test run"]
        : [0.35, "GitHub", "Image built and tried out"],
      [0.62, "AWS", "Signed in without a stored key"],
      [0.84, "GitHub", `Pushed ${digest}`],
      [0.95, "API", "The proof matches the request"],
    ],
    parts: brought ? [] : [["build", 0.05, 0.84]],
  };
  return [
    ...(brought ? [tryItOut(service, request, tryOut)] : []),
    comparing,
    building,
    ...(broken === "late"
      ? [writeVersion(service, digest, git), failToReplace(service, replace)]
      : replaceVersion(service, request, digest, [git, replace, check])),
  ];
}

/** Both writers are refused first. Then everything goes in an order in which nothing can come back. */
function removeWeb(): Scene[] {
  const [backup, block, git, application, balancer, images, roles, search] =
    removed.parts.map((part) => part.seconds);
  const step = { node: 2, step: "deleting", resumes: true };
  return [
    {
      ...step,
      say: "Saving backups and checking that everything belongs to this service",
      seconds: backup,
      lines: [
        [0.35, "Platform", "Catalog, Terraform states and Git history saved"],
        [0.85, "Check", "Every resource carries the ID of this service"],
      ],
    },
    {
      ...step,
      say: "Blocking both writers and proving it. This is the longest step",
      seconds: block,
      lines: [
        [0.12, "Check", "Both roles can still write to this service"],
        [0.24, "AWS", "Both roles blocked, also in running sessions"],
        [0.42, "Check", "GitHub tried to push an image. AWS refused"],
        [0.6, "Check", "The runner tried to lock its state. AWS refused"],
        [0.8, "Check", "New sessions are refused as well"],
        [0.95, "Terraform", "The lock now belongs to the removal"],
      ],
    },
    {
      ...step,
      say: "Deleting its resources in order",
      seconds: git,
      lines: [[0.6, "Git", "Branch archived. Nothing can deploy it again"]],
      parts: [["branch", 0, 0.6]],
    },
    {
      ...step,
      who: "Cluster",
      say: "The application goes first",
      seconds: application,
      lines: [
        [0.06, "Cluster", "Target binding deleted. No more requests arrive"],
        [0.4, "Argo CD", "Application deleted"],
        [0.85, "Cluster", "Pod and network rules are gone"],
      ],
      parts: [
        ["address", 0, 0.06],
        ["binding", 0, 0.06],
        ["app", 0.08, 0.4],
        ["pod", 0.4, 0.8],
        ["policy", 0.6, 0.85],
      ],
      answers: [0.06, false],
    },
    {
      ...step,
      who: "Terraform",
      say: "Load balancer: 0 to add, 0 to change, 8 to destroy",
      seconds: balancer,
      lines: [[0.85, "AWS", "Load balancer, target groups and rules are gone"]],
      parts: [["balancer", 0.05, 0.85]],
    },
    {
      ...step,
      who: "AWS",
      say: "Deleting the images, then their repository",
      seconds: images,
      lines: [
        [0.4, "Check", "Only images that the catalog knows are deleted"],
        [0.88, "AWS", "Image repository is gone"],
      ],
      parts: [["repository", 0.1, 0.88]],
    },
    {
      ...step,
      who: "AWS",
      say: "Deleting the roles last, because they carry the blocks",
      seconds: roles,
      lines: [
        [0.25, "Cluster", "Runner namespace deleted"],
        [0.6, "AWS", "Runner role is gone"],
        [0.95, "AWS", "Publisher role is gone"],
      ],
      parts: [
        ["namespace", 0.02, 0.25],
        ["runner", 0.27, 0.6],
        ["publisher", 0.62, 0.95],
      ],
    },
    {
      say: "Looking for anything that is left",
      seconds: search,
      node: 5,
      step: "waiting_deletion",
      resumes: true,
      lines: [
        [0.5, "Check", "AWS 0, cluster 0, branches 0"],
        [0.85, "API", "Deletion recorded. History and backups stay"],
      ],
    },
  ];
}

const PLAN = 8;
/** For a kind that has not run on AWS yet. */
const estimate = { report: null, created: 60, removed: 60 };

function terraform(service: DemoService, removal: boolean): Scene[] {
  const addresses = templateResources(service.template);
  const listed = removal ? [...addresses].reverse() : addresses;
  const run = terraformRuns[service.template] ?? estimate;
  const total = removal ? run.removed : run.created;
  // How the time is shared between the work and the look at its result is not in the reports.
  const look = Math.min(14, Math.round(total * 0.3));
  const count = `${listed.length} ${listed.length === 1 ? "resource" : "resources"}`;
  // What everything else belongs to comes last and takes the longest.
  const from = (i: number) => 0.03 + (i / listed.length) * 0.5;
  const to = (i: number) => (i === listed.length - 1 ? 0.96 : from(i + 1));
  // A bucket that still holds files is not removed. AWS is asked for them before anything of it goes.
  const ask = (at: number, answer: string): Line[] =>
    removal && service.template === "storage-bucket"
      ? [[at, "AWS", answer]]
      : [];
  return [
    {
      say: removal ? "Writing the plan of the removal" : "Writing the plan",
      seconds: PLAN,
      node: 2,
      step: "waiting_runner_approval",
      lines: [
        [0.2, "Terraform", "State locked in S3"],
        ...listed.map((address, i): Line => [
          0.35 + (i / listed.length) * 0.5,
          "Terraform",
          `${removal ? "-" : "+"} ${address}`,
        ]),
        [
          0.95,
          "Terraform",
          removal
            ? `Plan: 0 to add, 0 to change, ${listed.length} to destroy`
            : `Plan: ${listed.length} to add, 0 to change, 0 to destroy`,
        ],
        ...ask(0.98, "The bucket is empty. With files in it, this would wait"),
      ],
    },
    {
      say: `Applying exactly this plan: ${count}`,
      seconds: total - look,
      node: 2,
      step: "provisioning",
      gate: true,
      lines: [
        ...ask(0.02, "Asked once more: the bucket is still empty"),
        ...listed.map((address, i): Line => [
          to(i),
          "AWS",
          `${address} ${removal ? "deleted" : "created"}`,
        ]),
      ],
      parts: listed.map((address, i) => [address, from(i), to(i)]),
    },
    {
      who: removal ? "Check" : "Terraform",
      say: removal
        ? "Asking AWS for anything that is left of this service"
        : "Planning again: nothing may differ now",
      seconds: look,
      node: 5,
      step: removal ? "waiting_deletion" : "verifying_endpoint",
      lines: removal
        ? [
            [0.6, "AWS", "Nothing is listed any more"],
            [0.9, "API", "Deletion recorded. Its history stays"],
          ]
        : [
            [0.6, "Terraform", "No changes. AWS is what the template says"],
            [0.9, "API", "Result recorded"],
          ],
    },
  ];
}

export function scenesOf(service: DemoService, request: DemoRequest): Scene[] {
  if (!isApplication(service.template))
    return terraform(service, request.kind === "delete");
  return request.kind === "create"
    ? createWeb(service, request)
    : request.kind === "release"
      ? releaseWeb(service, request)
      : removeWeb();
}

/** The parts of the infrastructure that belong to this one service. */
export function partsOf(service: DemoService): Part[] {
  if (!isApplication(service.template))
    return templateResources(service.template).map((id) => ({
      id,
      where: "AWS account",
      name: names[id.split(".")[0]] ?? id,
      note: id,
    }));
  const resources = (count: number) =>
    `${count} ${count === 1 ? "resource" : "resources"}`;
  return [
    {
      id: "build",
      where: "GitHub",
      name: "Image build",
      note: "Without an AWS key",
    },
    {
      id: "branch",
      where: "GitHub",
      name: "Delivery branch",
      note: "Says which image runs",
    },
    {
      id: "runner",
      where: "AWS account",
      name: "Runner role",
      note: resources(owned.runner),
    },
    {
      id: "repository",
      where: "AWS account",
      name: "Image repository",
      note: resources(owned.repository),
    },
    {
      id: "publisher",
      where: "AWS account",
      name: "Publisher role",
      note: resources(owned.publisher),
    },
    {
      id: "balancer",
      where: "AWS account",
      name: "Load balancer",
      note: resources(owned.routing),
    },
    {
      id: "namespace",
      where: "Cluster",
      name: "Runner namespace",
      note: "For its own jobs",
    },
    {
      id: "app",
      where: "Cluster",
      name: "Argo CD application",
      note: "Follows the branch",
    },
    {
      id: "policy",
      where: "Cluster",
      name: "Network rules",
      note: service.settings.internet
        ? "HTTPS to the internet is open"
        : "Outgoing traffic is closed",
    },
    {
      id: "pod",
      where: "Cluster",
      name: "Pod",
      note: own(service)
        ? `${service.settings.memory} MB of memory`
        : "Runs the image",
    },
    {
      id: "binding",
      where: "Cluster",
      name: "Target binding",
      note: "Tells AWS where the Pod is",
    },
    {
      id: "address",
      where: "Internet",
      name: "Public address",
      note: addressOf(service).replace("http://", ""),
    },
  ];
}
const names: Record<string, string> = {
  aws_sqs_queue: "Queue",
  aws_db_subnet_group: "Private network",
  aws_security_group: "Firewall",
  aws_db_instance: "Database",
  aws_vpc_security_group_egress_rule: "Way from the cluster",
  aws_s3_bucket: "Bucket",
  aws_s3_bucket_ownership_controls: "Ownership",
  aws_s3_bucket_public_access_block: "No public access",
  aws_s3_bucket_server_side_encryption_configuration: "Encryption",
  aws_s3_bucket_versioning: "Earlier versions",
  aws_s3_bucket_policy: "Encrypted traffic only",
  aws_iam_role: "Role",
  aws_iam_role_policy_attachment: "Shell through AWS",
  aws_iam_instance_profile: "Role of the machine",
  aws_instance: "Machine",
};

/** Where the seconds come from, and whether each step has its own. A kind that has not run on AWS yet says so. */
export function timingOf(
  service: DemoService,
  request: DemoRequest,
): { report: string | null; steps: boolean } {
  if (!isApplication(service.template)) {
    const { report } = terraformRuns[service.template] ?? estimate;
    return { report, steps: false };
  }
  return {
    report:
      request.kind === "delete"
        ? removed.report
        : request.kind === "release" && request.database !== undefined
          ? withDatabase.report
          : own(service) || request.versionOf
            ? ownApp.report
            : request.kind === "release"
              ? answered.report
              : created.report,
    steps: true,
  };
}

/** What a finished service tells its owner. The values are made up, the labels are those of the template. */
export function outputsOf(service: DemoService): [string, string][] {
  const id = madeUp(service.id, 12);
  switch (service.template) {
    case "virtual-machine":
      return [
        ["Machine ID", `i-0${id}demo`],
        [
          "Private address",
          `10.42.16.${(parseInt(id.slice(0, 2), 16) % 240) + 9}`,
        ],
      ];
    case "postgres-database":
      return [
        ["Address", `idp-${id}.database.example`],
        ["Database name", "app"],
        ["Password, by its name in Secrets Manager", `rds!db-${id}`],
      ];
    case "storage-bucket":
      return [["Bucket name", `idp-${id}`]];
    case "message-queue":
      return [
        ["Queue address", `https://queue.example/idp-${id}`],
        [
          "Address for failed messages",
          `https://queue.example/idp-${id}-failed`,
        ],
      ];
    default:
      return isApplication(service.template)
        ? [["Address", addressOf(service)]]
        : [];
  }
}

export const short = (digest: string) => digest.slice(0, 15);
