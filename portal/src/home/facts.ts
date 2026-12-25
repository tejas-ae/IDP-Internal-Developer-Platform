/** Every measured number on the home page, next to the report it comes from. A test compares them. */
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
/** What Terraform tracks for one web service. */
export const owned = { routing: 8, repository: 1, publisher: 3, runner: 4 };
export const costs = {
  report: "evidence/aws-foundations/cost-estimate.json",
  platformPerDay: 7.83,
  servicePerMonth: 24,
};
