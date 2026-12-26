import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
vi.mock("./auth", () => ({ accessToken: vi.fn(), expireSession: vi.fn() }));
import { validMutation } from "./api";
import { DatabaseDialog, readyDatabases } from "./DatabaseDialog";
import {
  describeSteps,
  normalizeOperation,
  normalizeService,
  operationStatus,
  project,
} from "./domain";
import type { Operation, Service } from "./domain";
import { demoOperations, demoServices } from "./fixtures";
import { OperationHistory } from "./OperationHistory";
import { ServiceControlCenter } from "./ServiceControlCenter";
import { requestSentence } from "./summary";

const app: Service = {
  ...demoServices[0],
  name: "guestbook",
  template: "own-app",
  source: { repository: "tejas-ae/idp-example-app", branch: "main" },
  every_push: false,
  database: null,
};
const orders: Service = {
  ...demoServices[1],
  name: "orders",
  template: "postgres-database",
  team: app.team,
  desired_state: "present",
  observed_health: "healthy",
  used_by: [],
};
const change: Operation = {
  ...demoOperations[0],
  kind: "release",
  generation: 2,
  state: "succeeded",
  execution_step: "complete",
  finished_at: "2026-12-26T20:00:00Z",
  requested_source_commit: "1".repeat(40),
  trigger: "database",
  version_of: demoOperations[1].id,
  chosen_database: "orders",
};
const say = (o: Operation) =>
  requestSentence(
    o,
    project(o, "own-app"),
    describeSteps(o.kind, "own-app", true, o.trigger).map((s) => s.title),
  );
function details(service: Service, more = {}) {
  const operation = {
    ...demoOperations[0],
    service_id: service.id,
    generation: service.generation,
    state: "succeeded",
    kind: "create",
  };
  return renderToStaticMarkup(
    <ServiceControlCenter
      service={service}
      services={[service]}
      operation={operation}
      kind="Your own app"
      outputs={[]}
      evidence={null}
      loading={false}
      error=""
      canChange
      switching={false}
      restriction=""
      demo={false}
      onService={() => {}}
      onRequest={() => {}}
      onEvidence={() => {}}
      onEveryPush={() => {}}
      onDatabase={() => {}}
      onRelease={() => {}}
      onDelete={() => {}}
      {...more}
    />,
  );
}
function dialog(service: Service, databases: Service[], more = {}) {
  return renderToStaticMarkup(
    <DatabaseDialog
      service={service}
      databases={databases}
      busy={false}
      error=""
      allowed
      onClose={() => {}}
      onNew={() => {}}
      onChoose={() => {}}
      {...more}
    />,
  );
}

describe("The database of an app", () => {
  it("is read from the API, and an older API leaves it out", () => {
    const row = { ...app, database: { id: orders.id, name: "orders" } };
    expect(normalizeService(row).database).toEqual({
      id: orders.id,
      name: "orders",
    });
    expect(normalizeService(app).database).toBeNull();
    const { database: _, ...older } = app;
    expect("database" in normalizeService(older)).toBe(false);
    expect(
      normalizeService({ ...row, database: "orders" }).database,
    ).toBeNull();
    // No other kind of service has one, whatever somebody sends.
    expect(
      "database" in normalizeService({ ...row, template: "python-http" }),
    ).toBe(false);
    const users = [{ id: app.id, name: "guestbook" }, { id: 5 }];
    expect(normalizeService({ ...orders, used_by: users }).used_by).toEqual([
      users[0],
    ]);
    expect(normalizeOperation(change).chosen_database).toBe("orders");
  });
  it("stands in the details of the app, and the apps in those of the database", () => {
    expect(details(app)).toMatch(/<dt>Database<\/dt><dd>None · <button/);
    expect(details(app)).toContain("Use one");
    const connected = { ...app, database: { id: orders.id, name: "orders" } };
    expect(details(connected)).toMatch(/<dd>orders · <button[^>]*>Change</);
    expect(details(connected, { canChange: false })).toContain(
      "<dd>orders</dd>",
    );
    expect(details(orders)).toContain("<dt>Used by</dt><dd>No app yet</dd>");
    expect(
      details({ ...orders, used_by: [{ id: app.id, name: "guestbook" }] }),
    ).toContain("<dd>guestbook</dd>");
    // The demo and an older API say nothing about databases.
    const { database: _, ...silent } = app;
    expect(details(silent)).not.toContain("<dt>Database</dt>");
  });
  it("can only be one of the team that is ready", () => {
    const wrong = [
      { ...orders, team: "another" },
      { ...orders, desired_state: "absent" },
      { ...orders, observed_health: null },
      { ...orders, template: "storage-bucket" },
    ];
    expect(readyDatabases([...wrong, orders], app.team)).toEqual([orders]);
  });
  it("is chosen in one dialog, also when there is nothing to choose", () => {
    const first = dialog(app, [orders]);
    // The only one is chosen already, and nothing is sent before somebody says so.
    expect(first).toMatch(/checked=""[^>]*\/><span><strong>orders<\/strong>/);
    expect(first).toContain("No app uses it yet");
    expect(first).toContain("Use this database");
    expect(first).toContain("the one from before comes back by itself");
    const shared = {
      ...orders,
      used_by: [
        { id: app.id, name: "guestbook" },
        { id: "x", name: "shop" },
      ],
    };
    const connected = { ...app, database: { id: orders.id, name: "orders" } };
    const now = dialog(connected, [shared]);
    expect(now).toContain("Also used by shop");
    expect(now).toContain("Its data stays there");
    // As it is, there is nothing to save.
    expect(now).toMatch(/<button class="primary" disabled="">Use this/);
    const none = dialog(app, []);
    expect(none).toContain("Your team has no database that is ready");
    expect(none).toContain("New service");
  });
});

describe("The request behind it", () => {
  it("says what it does, while it works and afterwards", () => {
    expect(say(change)).toMatch(
      /^The app was connected to the database orders on /,
    );
    expect(say({ ...change, chosen_database: null })).toMatch(
      /^The app was disconnected from its database on .* Its data stays there\.$/,
    );
    const working = { ...change, state: "running", finished_at: null };
    working.execution_step = "waiting_deployment";
    expect(operationStatus(working).label).toBe("Changing its database");
    expect(say(working)).toContain("started once more with its new setting");
    const saved = { ...working, state: "accepted", execution_step: "accepted" };
    expect(operationStatus(saved).label).toBe("Waiting to change its database");
    // The version is the same as before, so nobody may think that it was the problem.
    const failed = { ...change, state: "failed", went_back: true };
    expect(say(failed)).toMatch(
      /^The app was started with the database orders and was not healthy\./,
    );
    expect(say({ ...failed, chosen_database: null })).toContain(
      "without its database and was not healthy",
    );
    expect(
      requestSentence(
        { ...failed, went_back: false },
        [],
        [],
        "The database could not be reached.",
      ),
    ).toBe(
      "The database of this app did not change. The database could not be reached. The app keeps running as before.",
    );
    const steps = describeSteps("release", "own-app", true, "database");
    expect(steps[3].title).toBe("Prepare its database");
    expect(describeSteps("release", "own-app", true)[3].title).toBe(
      "Take the earlier image",
    );
  });
  it("is named in the history", () => {
    const html = renderToStaticMarkup(
      <OperationHistory
        services={[app]}
        service={app}
        page={{
          service_id: app.id,
          items: [change, { ...change, id: "2", chosen_database: null }],
          next_before_generation: null,
          observed_at: "2026-12-26T20:00:00Z",
          coverage: "operation_snapshots",
        }}
        loading={false}
        error=""
        onService={() => {}}
        onSelect={() => {}}
        onRefresh={() => {}}
        onOlder={() => {}}
      />,
    );
    expect(html).toContain("Version 1111111, with the database orders");
    expect(html).toContain("Version 1111111, without a database");
  });
  it("is only kept for another try if it is complete", () => {
    const path = `/v1/services/${app.id}/database`;
    const body = { expected_generation: 2, database: orders.id };
    const good = [body, { ...body, database: null }];
    for (const b of good)
      expect(validMutation({ method: "PUT", path, body: b })).toBe(true);
    for (const b of [
      { expected_generation: 2 },
      { ...body, database: "orders" },
      { ...body, expected_generation: 0 },
      { ...body, more: 1 },
    ])
      expect(validMutation({ method: "PUT", path, body: b })).toBe(false);
    const create = {
      name: "shop",
      team: "demo-team",
      template: "own-app",
      environment: "dev",
      inputs: { repository: "tejas-ae/idp-example-app" },
      database: orders.id,
    };
    const ask = (b: object) =>
      validMutation({ method: "POST", path: "/v1/services", body: b });
    expect(ask(create)).toBe(true);
    expect(ask({ ...create, database: "orders" })).toBe(false);
    expect(ask({ ...create, template: "storage-bucket" })).toBe(false);
  });
});
