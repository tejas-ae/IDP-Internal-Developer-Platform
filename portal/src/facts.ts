/** Every measured number on the home page and in the demo, next to the report it comes from. Tests compare them. */
export const created = {
  report: "evidence/aws-install/portal-request-check.json",
  day: "December 25, 2026",
  service: "test-service",
  steps: [
    { name: "Infrastructure", seconds: 88 },
    { name: "Publisher role", seconds: 36 },
    { name: "Image", seconds: 79 },
    { name: "Deployment", seconds: 21 },
    { name: "Load balancer", seconds: 189 },
    { name: "Check", seconds: 6 },
  ],
};
export const released = {
  report: "evidence/aws-install/aws-release-check.json",
  /** From the accepted request to the recorded result. */
  seconds: 69.8,
  /** The worker was stopped after the result was saved. Its replacement finished the same request. */
  recovery: 15.8,
};
/** Somebody asked the address twice a second while another release ran. */
export const answered = {
  report: "evidence/aws-install/portal-release-check.json",
  requests: 193,
  /** Compare, image, Git, Argo CD, check. */
  steps: [5, 51, 10, 11, 7],
  /** Another release, whose build was cancelled on purpose. From the request until it was closed. */
  closed: 43,
};
/** The first app of a developer that went the whole way without help. */
export const ownApp = {
  report: "evidence/aws-install/push-check.json",
  /** Try it out, infrastructure, publisher role, image, deployment, load balancer, check. */
  created: [46, 80, 29, 82, 26, 180, 5],
  /** Try it out, compare, image, Git, Argo CD, check. */
  released: [40, 5, 66, 3, 19, 20],
  /** An earlier version that a person chose. Compare, Git, Argo CD, check. Nothing is built. */
  broughtBack: [5, 3, 20, 20],
  /** After a push: the look whether a release can start. */
  looked: 14,
  /** A version that failed only in the cluster. Try it out, compare, image, Git, and the wait until it was given up. */
  takenBack: [40, 4, 66, 4, 132],
  /** The way back that the platform asked for itself. Compare, Git, Argo CD, check. */
  cameBack: [5, 4, 18, 7],
};
/** An app that got a database of its team, and gave it back. Each starts the running version once more. */
export const withDatabase = {
  report: "evidence/aws-install/app-database-check.json",
  /** Compare, its user and its database with the line in Git, Argo CD, check. */
  connected: [5, 16, 21, 7],
  /** Compare, Git, Argo CD, check. */
  ended: [5, 3, 19, 8],
};
const others = "evidence/aws-install/other-kinds-check.json";
/** The kinds that come from Terraform. The reports have the whole time from the approved plan to the result. */
export const terraformRuns: Record<
  string,
  { report: string; created: number; removed: number }
> = {
  "message-queue": {
    report: "evidence/aws-install/queue-check.json",
    created: 58,
    removed: 91,
  },
  "storage-bucket": { report: others, created: 12, removed: 10 },
  "virtual-machine": { report: others, created: 35, removed: 38 },
  "postgres-database": { report: others, created: 471, removed: 424 },
};
/** The names are ours, the keys and seconds are those of the report. */
export const removed = {
  report: "evidence/aws-install/portal-deletion-check.json",
  parts: [
    {
      name: "Back up and check",
      keys: ["backups_and_inventory"],
      seconds: 86,
    },
    {
      name: "Block both writers",
      keys: [
        "block_until_both_writers_were_refused",
        "last_observation_and_lock_handoff",
      ],
      seconds: 252,
    },
    { name: "Archive the branch", keys: ["git_retired"], seconds: 2 },
    {
      name: "Delete the application",
      keys: ["application_removed"],
      seconds: 100,
    },
    { name: "Delete the load balancer", keys: ["route_removed"], seconds: 35 },
    { name: "Delete the images", keys: ["registry_removed"], seconds: 32 },
    { name: "Delete the roles", keys: ["identities_removed"], seconds: 101 },
    { name: "Search for leftovers", keys: ["absence_verified"], seconds: 3 },
  ],
};
/** What Terraform tracks for one web service. */
export const owned = { routing: 8, repository: 1, publisher: 3, runner: 4 };
export const costs = {
  report: "evidence/aws-foundations/cost-estimate.json",
  platformPerDay: 7.83,
  servicePerMonth: 24,
};
