import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
vi.mock("./auth", () => ({
  accessToken: vi.fn().mockResolvedValue("memory-only-token"),
  expireSession: vi.fn(),
}));
import { ProposalDialog } from "./AgentProposals";
import { DeleteDialog } from "./DeleteDialog";
import { dateLabel, normalizeOperation, operationStatus } from "./domain";
import { demoOperations, demoServices } from "./fixtures";
import type { Proposal } from "./proposals";
import { ReleaseDialog } from "./ReleaseDialog";
import { promise, waitsFrom } from "./starts";
import type { Starts, Waits } from "./starts";
import { requestSentence } from "./summary";
import {
  bundledTemplates,
  demoTemplates,
  normalizeTemplates,
} from "./templates";

const looked_at = "2026-12-27T19:52:55Z";
const byHand =
  'This kind of service does not start by itself here. Whoever runs the platform starts it with "service_requests.py create small-vm".';
const waits = (change: Partial<Waits>): Waits => ({
  by_itself: true,
  because: null,
  watched: true,
  looked_at,
  ...change,
});
const saved = normalizeOperation({
  ...demoOperations[0],
  kind: "create",
  state: "accepted",
  execution_step: "accepted",
  delivery_status: "held",
  finished_at: null,
});
const said = (known: Waits | null) =>
  requestSentence({ ...saved, waits: known }, [], []);
const since = `It has been waiting since ${dateLabel(saved.accepted_at)}.`;

const answers: [Starts, RegExp | null][] = [
  ["by itself", /starts by itself\./],
  ["by hand", /does not start by itself\. Somebody who runs the platform/],
  ["not now", /Nobody is looking for requests right now/],
  [null, null],
];
const machine = demoServices.find((s) => s.template === "virtual-machine")!;
const template = bundledTemplates.find((t) => t.name === "virtual-machine")!;
const common = {
  demo: false,
  busy: false,
  error: "",
  allowed: true,
  onClose: () => {},
};
const proposal: Proposal = {
  id: "e4d7afe9-fda8-4680-848f-cce062cf0d3b",
  team: "demo-team",
  service_id: null,
  service: null,
  agent: "Test editor",
  kind: "create",
  request: {
    name: "small-vm",
    template: "virtual-machine",
    inputs: { size: "t4g.small", disk_gb: 8 },
  },
  digest: "a".repeat(64),
  reason: "A small machine for the build.",
  proposed_at: "2026-12-27T19:52:11Z",
  expires_at: "2099-12-28T19:52:11Z",
  state: "open",
  operation_id: null,
  yours: true,
  database: null,
  version: null,
  monthly: 12.9,
};

describe("Before somebody asks", () => {
  it.each(answers)(
    "every dialog promises what is true for %s",
    (starts, text) => {
      const dialogs = [
        <ProposalDialog
          {...common}
          proposal={proposal}
          template={template}
          starts={starts}
          onDecide={() => {}}
        />,
        <DeleteDialog
          {...common}
          service={machine}
          template={{ ...template, starts }}
          onDelete={() => {}}
        />,
        <ReleaseDialog
          {...common}
          service={demoServices[0]}
          starts={starts}
          onRelease={() => {}}
        />,
      ];
      for (const dialog of dialogs) {
        const html = renderToStaticMarkup(dialog);
        if (text) expect(html).toMatch(text);
        // Whoever does not know says nothing. That was the mistake: a promise for every kind.
        else expect(html).not.toMatch(/by itself|Nobody is looking/);
      }
    },
  );
  it("takes the answer from the platform and invents none", () => {
    const known = (starts?: unknown) =>
      normalizeTemplates([{ ...template, ...(starts ? { starts } : {}) }])[0]
        .starts;
    expect(known("by hand")).toBe("by hand");
    // An older API says nothing, and a newer one may say something that this page does not know.
    expect([known(), known("tomorrow"), known(true)]).toEqual([
      null,
      null,
      null,
    ]);
    expect(promise(undefined)).toBe("");
    // In the demo everything really does start by itself.
    expect(new Set(demoTemplates.map((t) => t.starts))).toEqual(
      new Set(["by itself"]),
    );
  });
});

describe("While a request waits", () => {
  it("repeats the reason of the platform", () => {
    expect(said(waits({ by_itself: false, because: byHand }))).toBe(
      `The request is saved. ${byHand} ${since}`,
    );
    expect(said(waits({}))).toBe(
      `The request is saved. It starts by itself. ${since}`,
    );
  });
  it("says when nobody is looking any more, whatever was said before", () => {
    const text = said(waits({ watched: false, because: "It is your turn." }));
    expect(text).toBe(
      `The request is saved. Nobody is looking for requests right now. The last look was on ${dateLabel(looked_at)}. ${since}`,
    );
  });
  it("calls it waiting for an operator only if one is needed", () => {
    const label = (known: Waits | null) =>
      operationStatus({ ...saved, waits: known }).label;
    expect(label(null)).toBe("Awaiting operator");
    expect(label(waits({ by_itself: false, because: byHand }))).toBe(
      "Awaiting operator",
    );
    expect(label(waits({}))).toBe("Accepted");
  });
  it("reads only a complete record", () => {
    expect(waitsFrom(waits({ because: byHand }))?.because).toBe(byHand);
    for (const wrong of [null, "soon", {}, { ...waits({}), watched: "yes" }])
      expect(waitsFrom(wrong)).toBeNull();
    expect(normalizeOperation({ ...saved, waits: waits({}) }).waits).toEqual(
      waits({}),
    );
  });
});
