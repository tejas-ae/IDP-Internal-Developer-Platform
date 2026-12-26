import { describe, expect, it } from "vitest";
import {
  bundledTemplates,
  costText,
  normalizeTemplates,
  readSetting,
  readSettings,
  settingText,
  startingDraft,
  templateTitle,
  textHint,
  webService,
} from "./templates";
import type { Template } from "./templates";

const machine = bundledTemplates.find((t) => t.name === "virtual-machine")!;
const bucket = bundledTemplates.find((t) => t.name === "storage-bucket")!;
const size = machine.inputs.find((f) => f.name === "size")!;
const disk = machine.inputs.find((f) => f.name === "disk_gb")!;
const versions = bucket.inputs[0];

describe("Templates and the form built from them", () => {
  it("offers the web services first and every folder once", () => {
    expect(bundledTemplates.slice(0, 2).map((t) => t.name)).toEqual([
      "python-http",
      "own-app",
    ]);
    expect(webService.map((t) => t.name)).toEqual(["python-http"]);
    const others = bundledTemplates.slice(2).map((t) => t.title);
    expect(others).toEqual([...new Set(others)].sort());
    expect(others).toContain("Virtual machine");
  });
  it("reads the list of the API in the same form", () =>
    expect(
      normalizeTemplates(JSON.parse(JSON.stringify(bundledTemplates))),
    ).toEqual(bundledTemplates));
  it("starts with choices that can be sent as they are", () => {
    // Only the developer knows the repository of an own app. Everything else has a good default.
    const complete = bundledTemplates.filter((t) => t.name !== "own-app");
    for (const template of complete) {
      const settings = readSettings(template, startingDraft(template))!;
      expect(Object.keys(settings)).toEqual(template.inputs.map((f) => f.name));
      for (const field of template.inputs)
        expect(settings[field.name]).toBe(field.default);
    }
  });
  it.each(["", "7", "201", "20.5", "1e2", "-20", "twenty"])(
    "does not accept %j as a disk size",
    (value) => {
      expect(readSetting(disk, { disk_gb: value })).toBeNull();
      expect(
        readSettings(machine, { size: "t4g.small", disk_gb: value }),
      ).toBeNull();
    },
  );
  it("sends numbers as numbers and only offered sizes", () => {
    expect(
      readSettings(machine, { size: "t4g.large", disk_gb: " 50 " }),
    ).toEqual({ size: "t4g.large", disk_gb: 50 });
    expect(readSetting(size, { size: "x2iedn.32xlarge" })).toBeNull();
    expect(readSetting(versions, { keep_versions: "yes" })).toBeNull();
  });
  describe("for an app that the developer brings along", () => {
    const own = bundledTemplates.find((t) => t.name === "own-app")!;
    const [repository, branch, path] = own.inputs;
    const read = (field: typeof repository, value: string) =>
      readSetting(field, { [field.name]: value });
    it("waits for the repository and fills in the rest", () => {
      const draft = startingDraft(own);
      expect(draft).toMatchObject({ repository: "", branch: "main" });
      expect(readSettings(own, draft)).toBeNull();
      expect(
        readSettings(own, { ...draft, repository: "tejas-ae/idp-example-app" }),
      ).toEqual({
        repository: "tejas-ae/idp-example-app",
        branch: "main",
        health_path: "/",
        memory: "256",
        internet: false,
      });
    });
    it("takes an address that was copied from the browser", () => {
      for (const copied of [
        "https://github.com/tejas-ae/idp-example-app",
        " https://github.com/Tejas-AE/idp-example-app/ ",
        "github.com/tejas-ae/idp-example-app.git",
      ])
        expect(`${read(repository, copied)}`.toLowerCase()).toBe(
          "tejas-ae/idp-example-app",
        );
    });
    it.each([
      [repository, "somebody/app"],
      [repository, "tejas-ae"],
      [repository, "tejas-ae/../x"],
      [repository, "https://example.com/tejas-ae/app"],
      [branch, "-x"],
      [branch, "a..b"],
      [branch, "main.lock"],
      [branch, ""],
      [path, "healthz"],
      [path, "/ready?x=1"],
      [path, "//example.com"],
    ])("does not accept %o", (field, value) =>
      expect(read(field, value)).toBeNull(),
    );
    it("says in the form what is expected", () => {
      expect(textHint(repository)).toContain("tejas-ae");
      expect(textHint(path)).toContain("200");
      expect(settingText(repository, "tejas-ae/x")).toBe("tejas-ae/x");
    });
  });
  it("repeats the choices in words", () => {
    expect(settingText(size, "t4g.small")).toBe("Small, 2 CPU and 2 GB");
    expect(settingText(disk, 50)).toBe("50 GB");
    expect(settingText(versions, true)).toBe("Yes");
    expect(settingText(versions, false)).toBe("No");
  });
  it("says what the chosen settings cost", () => {
    const cost = (size: string, disk_gb: number) =>
      costText(machine, { size, disk_gb });
    expect(cost("t4g.small", 20)).toBe("About $14 a month with these settings");
    expect(cost("t4g.large", 200)).toBe(
      "About $65 a month with these settings",
    );
    // Without a complete form, or where use decides, the general sentence stays.
    expect(costText(machine, null)).toBe(machine.cost);
    expect(costText(bucket, { keep_versions: true })).toBe(bucket.cost);
    expect(costText(webService[0], {})).toBe(webService[0].cost);
  });
  it("names a service that this portal does not know by its template", () => {
    expect(templateTitle("virtual-machine")).toBe("Virtual machine");
    expect(templateTitle("search-index")).toBe("search-index");
    expect(
      templateTitle("search-index", [
        { ...machine, name: "search-index", title: "Search index" },
      ]),
    ).toBe("Search index");
  });
  const change = (values: Partial<Record<keyof Template, unknown>>) => [
    { ...machine, ...values },
  ];
  it.each([
    ["not a list", {}],
    ["a repeated name", [machine, machine]],
    ["a name with a path", change({ name: "../admin" })],
    ["a missing cost", change({ cost: "" })],
    ["a missing price", change({ monthly: undefined })],
    [
      "a size with a negative price",
      change({
        inputs: [
          {
            ...size,
            options: [{ value: "t4g.small", label: "Small", monthly: -1 }],
          },
        ],
      }),
    ],
    ["a wrong way of delivery", change({ delivery: "application" })],
    [
      "an unknown kind of field",
      change({ inputs: [{ ...disk, type: "file" }] }),
    ],
    [
      "a text without a known format",
      change({
        inputs: [{ name: "x", label: "X", type: "text", format: "any" }],
      }),
    ],
    [
      "a repository without known owners",
      change({
        inputs: [{ name: "x", label: "X", type: "text", format: "repository" }],
      }),
    ],
    [
      "a number without a default",
      change({ inputs: [{ ...disk, default: undefined }] }),
    ],
    [
      "a default outside its range",
      change({ inputs: [{ ...disk, default: 7 }] }),
    ],
    [
      "a choice without options",
      change({ inputs: [{ ...size, options: [] }] }),
    ],
    [
      "a range that is no number",
      change({ inputs: [{ ...disk, max: "200" }] }),
    ],
  ])("refuses %s", (_, value) =>
    expect(() => normalizeTemplates(value)).toThrow(),
  );
});
