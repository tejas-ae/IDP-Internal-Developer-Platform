import { afterEach, describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
vi.mock("./auth", () => ({
  accessToken: vi.fn().mockResolvedValue("memory-only-token"),
  expireSession: vi.fn(),
}));
import { apiFor } from "./api";
import { paidAt, runsOf } from "./demo/run";
import { change, create, decide, newWorld } from "./demo/world";
import type { World } from "./demo/world";
import { demoOperations, demoServices } from "./fixtures";
import { ServiceControlCenter } from "./ServiceControlCenter";
import { CostLine, SpendingPage } from "./SpendingPage";
import {
  age,
  apiTime,
  inMonth,
  money,
  months,
  normalizeSpending,
  pace,
  price,
  spent,
} from "./spending";
import type { Paid, Spending } from "./spending";
import { bundledTemplates, priceOf } from "./templates";

const HOUR = 3_600_000;
const at = (text: string) => Date.parse(text);
const NOW = at("2026-12-27T12:00:00Z");
const id = (digit: number) => `00000000-0000-4000-8000-00000000000${digit}`;
const paid = (digit: number, change: Partial<Paid> = {}): Paid => ({
  id: id(digit),
  name: `service-${digit}`,
  team: "platform",
  template: "python-http",
  monthly: 24,
  since: NOW - 10 * HOUR,
  until: null,
  ...change,
});
const text = (html: string) =>
  html
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ")
    .replaceAll(" ,", ",");
afterEach(() => vi.unstubAllGlobals());

describe("What a service costs", () => {
  it("is its price for the time that it exists, and a month has 730 hours", () => {
    expect(spent(paid(1, { since: NOW - 730 * HOUR }), NOW)).toBeCloseTo(24, 9);
    expect(spent(paid(1), NOW)).toBeCloseTo((24 * 10) / 730, 9);
    // It stops when the removal is proven, and nothing is paid before the start.
    expect(spent(paid(1, { until: NOW - 9 * HOUR }), NOW)).toBeCloseTo(
      24 / 730,
      9,
    );
    expect(spent(paid(1, { since: NOW + HOUR }), NOW)).toBe(0);
    expect(spent(paid(1, { monthly: 0 }), NOW)).toBe(0);
    expect(spent(paid(1, { monthly: null }), NOW)).toBe(0);
  });
  it("is divided between the months in which it existed", () => {
    const item = paid(1, { since: at("2026-10-31T22:00:00Z") });
    const [december, november, october, ...earlier] = months([item], NOW);
    expect(earlier).toEqual([]);
    expect([december, november, october].map((m) => m.name)).toEqual([
      "December 2026",
      "November 2026",
      "October 2026",
    ]);
    const parts = [december, november, october].map(
      (month) => inMonth([item], month, NOW)[0].dollars,
    );
    expect(parts[2]).toBeCloseTo((24 * 2) / 730, 9);
    expect(parts[1]).toBeCloseTo((24 * 720) / 730, 9);
    expect(parts.reduce((a, b) => a + b)).toBeCloseTo(spent(item, NOW), 9);
  });
  it("counts a month only from its first to its last moment, across the new year", () => {
    const later = at("2027-01-02T00:00:00Z");
    const gone = paid(1, {
      since: at("2026-12-30T00:00:00Z"),
      until: at("2027-01-01T00:00:00Z"),
    });
    const [january, december] = months([gone], later);
    expect([january.name, december.name]).toEqual([
      "January 2027",
      "December 2026",
    ]);
    expect(inMonth([gone], january, later)).toEqual([]);
    expect(inMonth([gone], december, later)).toHaveLength(1);
    // Without any service there is still a month to look at.
    expect(months([], later)).toEqual([january]);
  });
  it("shows what costs most first, and the pace only of what runs", () => {
    const items = [
      paid(1, { monthly: 13.98 }),
      paid(2),
      paid(3, { until: NOW - HOUR }),
    ];
    const [month] = months(items, NOW);
    expect(inMonth(items, month, NOW).map(({ item }) => item.name)).toEqual([
      "service-2",
      "service-3",
      "service-1",
    ]);
    expect(pace(items)).toBeCloseTo(37.98, 9);
  });
  it("uses the clock of the API, whatever the one of the browser says", () => {
    const spending: Spending = { items: [], asOf: NOW, seen: 5000 };
    expect(apiTime(spending, 5000 + HOUR)).toBe(NOW + HOUR);
    // A clock that was set back does not make anything cheaper.
    expect(apiTime(spending, 1000)).toBe(NOW);
  });
  it("is written in cents, with the part that is still growing apart from them", () => {
    expect(money(1234.5678)).toEqual({ cents: "$1,234.56", rest: "78" });
    expect(money(0)).toEqual({ cents: "$0.00", rest: "00" });
    expect([price(24), price(13.98), price(37.5)]).toEqual([
      "$24",
      "$13.98",
      "$37.50",
    ]);
    expect(
      [30_000, 5 * 60_000, 60 * 60_000, 134 * 60_000, 48 * HOUR, 50 * HOUR].map(
        age,
      ),
    ).toEqual([
      "less than a minute",
      "5 min",
      "1 h",
      "2 h 14 min",
      "2 d",
      "2 d 2 h",
    ]);
  });
  it("comes from the settings that were chosen, like in the catalog", () => {
    const of = (name: string) => bundledTemplates.find((t) => t.name === name)!;
    expect(
      priceOf(of("postgres-database"), {
        size: "db.t4g.small",
        storage_gb: 100,
        backup_days: 1,
      }),
    ).toBeCloseTo(34.86, 9);
    expect(
      priceOf(of("virtual-machine"), { size: "t4g.small", disk_gb: 20 }),
    ).toBeCloseTo(13.86, 9);
    expect(priceOf(of("storage-bucket"), { keep_versions: true })).toBe(0);
  });
});

describe("The answer of the API", () => {
  const row = {
    service_id: id(1),
    team: "platform",
    name: "orders",
    template: "postgres-database",
    since: "2026-12-27T01:00:57+00:00",
    until: null,
    monthly: 13.98,
  };
  const answer = (change = {}) => ({
    as_of: "2026-12-27T12:00:00+00:00",
    items: [{ ...row, ...change }],
  });
  it("is asked for at its own address", async () => {
    const fetched = vi.fn().mockResolvedValue(Response.json(answer()));
    vi.stubGlobal("fetch", fetched);
    const found = await apiFor("local").spending(AbortSignal.timeout(1000));
    expect(fetched.mock.calls[0][0]).toBe("/api/v1/spending");
    expect(found.asOf).toBe(NOW);
    expect(found.items).toEqual([
      {
        id: id(1),
        team: "platform",
        name: "orders",
        template: "postgres-database",
        monthly: 13.98,
        since: at("2026-12-27T01:00:57Z"),
        until: null,
      },
    ]);
  });
  it.each([
    { monthly: -1 },
    { monthly: "24" },
    { since: "yesterday" },
    { until: "2026-12-26T00:00:00Z" },
    { until: undefined },
    { service_id: "1" },
    { name: "" },
  ])("is not used if something in it cannot be right: %j", (change) =>
    expect(() => normalizeSpending(answer(change), 0)).toThrow("Unsupported"),
  );
});

describe("The page about the spending", () => {
  const show = (items: Paid[] | null, services = demoServices) =>
    renderToStaticMarkup(
      <SpendingPage
        spending={items && { items, asOf: NOW, seen: Date.now() }}
        missing="Loading what each service costs…"
        templates={bundledTemplates}
        services={services}
        onOpen={() => {}}
      />,
    );
  const items = [
    paid(1),
    paid(2, {
      template: "postgres-database",
      monthly: 13.98,
      since: NOW - 2 * HOUR,
    }),
    paid(3, { since: NOW - 60 * HOUR, until: NOW - 50 * HOUR }),
  ];
  it("shows each service that runs, and puts the deleted ones together", () => {
    const html = show(items);
    const [running, deleted] = html.split("<details");
    expect(text(running)).toContain("service-1 Python web service, for 10 h");
    expect(text(running)).toContain("$0.32 88 $24 a month");
    expect(text(running)).toContain(
      "service-2 PostgreSQL database, for 2 h $0.03 83 $13.98 a month",
    );
    expect(running).not.toContain("service-3");
    expect(text(deleted)).toContain("1 deleted service, $0.32 this month");
    expect(text(deleted)).toContain(
      "service-3 Python web service, deleted after 10 h",
    );
    // This month, an hour, and a month at this pace.
    expect(text(html)).toContain(
      "$0.69 58 This month 3 services since the first of the month " +
        "$0.05 20 An hour 2 services are running now " +
        "$37.98 A month If everything stays as it is",
    );
    // Everything began in this month, so there is nothing to choose.
    expect(html).not.toContain("<select");
  });
  it("says that it is an estimate, and what the platform costs without any service", () => {
    const html = text(show([]));
    expect(html).toContain("No service is running");
    expect(html).toContain("The platform itself");
    expect(html).toContain("$7.83 a day");
    expect(html).toContain("An estimate");
    expect(html).toContain("The bill itself comes from AWS");
  });
  it("lets people choose an earlier month if there is one", () => {
    const html = show([paid(1, { since: at("2026-10-31T22:00:00Z") })]);
    const choices = [...html.matchAll(/<option[^>]*>([^<]+)</g)];
    expect(choices.map(([, name]) => name)).toEqual([
      "December 2026",
      "November 2026",
      "October 2026",
    ]);
  });
  it("does not show a price where there is none", () => {
    const html = text(
      show([paid(1, { monthly: 0 }), paid(2, { monthly: null })]),
    );
    expect(html).toContain("– Only what you use");
    expect(html).toContain("– Its price is not known here");
  });
  it("has a link only to a service that can be opened", () => {
    const [open] = demoServices;
    const html = show(
      [paid(1, { id: open.id, name: open.name }), paid(2)],
      [open],
    );
    expect(html).toContain(`<button class="link">${open.name}</button>`);
    expect(html).toContain("<strong>service-2</strong>");
  });
  it("says what is missing as long as nothing is known", () =>
    expect(show(null)).toContain("Loading what each service costs…"));
});

describe("The cost next to a service", () => {
  const spending: Spending = {
    items: [
      paid(1),
      paid(2, { until: NOW - 5 * HOUR }),
      paid(3, { monthly: 0 }),
    ],
    asOf: NOW,
    seen: Date.now(),
  };
  const line = (digit: number) =>
    text(
      renderToStaticMarkup(
        <CostLine spending={spending} service={id(digit)} />,
      ),
    ).trim();
  it("counts while it runs, and stands still after its deletion", () => {
    expect(line(1)).toBe("$0.32 88 so far, $24 a month");
    expect(line(2)).toBe("$0.16 44 in all");
    expect(line(3)).toBe("Only what you use");
    // Nobody has started this one.
    expect(line(4)).toBe("");
  });
  it("is one of the facts about a service", () => {
    const [service] = demoServices;
    const facts = (items: Paid[]) =>
      renderToStaticMarkup(
        <ServiceControlCenter
          service={service}
          services={[service]}
          operation={demoOperations[0]}
          kind="Python web service"
          spending={{ ...spending, items }}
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
          onRelease={() => {}}
          onDelete={() => {}}
        />,
      );
    expect(text(facts([paid(1, { id: service.id })]))).toContain(
      "Cost $0.32 88 so far, $24 a month",
    );
    expect(facts([])).not.toContain("<dt>Cost</dt>");
  });
});

describe("The costs in the demo", () => {
  const costs = (world: World, now: number, name: string) =>
    paidAt(runsOf(world), now).find((item) => item.name === name);
  it("begin with the work on AWS, not with the request, and end with the deletion", () => {
    const empty: World = { ...newWorld(NOW), services: [], requests: [] };
    const draft = {
      name: "orders",
      team: "platform",
      template: "postgres-database",
      settings: { size: "db.t4g.micro", storage_gb: 20, backup_days: 7 },
    };
    const service = id(9);
    let world = create(empty, NOW, draft, service);
    const [request] = world.requests;
    // Nobody has approved the plan, so nothing exists.
    expect(costs(world, NOW + HOUR, "orders")).toBeUndefined();
    const refused = decide(world, NOW + HOUR, request.id, "refused");
    expect(costs(refused, NOW + 2 * HOUR, "orders")).toBeUndefined();
    world = decide(world, NOW + HOUR, request.id, "approved");
    expect(costs(world, NOW + 2 * HOUR, "orders")).toMatchObject({
      monthly: 13.98,
      since: NOW + HOUR,
      until: null,
    });
    world = change(world, NOW + 3 * HOUR, service, "delete");
    world = decide(
      world,
      NOW + 4 * HOUR,
      world.requests.at(-1)!.id,
      "approved",
    );
    const { end } = runsOf(world).at(-1)!;
    expect(costs(world, end! - 1, "orders")!.until).toBeNull();
    expect(costs(world, end!, "orders")!.until).toBe(end);
  });
  it("begin for an own app only after its code has answered", () => {
    const world = newWorld(NOW);
    const run = runsOf(world).find(
      ({ service, request }) =>
        service.name === "guestbook" && request.kind === "create",
    )!;
    const [tryOut, infrastructure] = run.scenes;
    expect(costs(world, tryOut.to - 1, "guestbook")).toBeUndefined();
    expect(costs(world, NOW, "guestbook")!.since).toBe(infrastructure.from);
  });
});
