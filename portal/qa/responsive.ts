import { portalPages, viewLinkHash } from "../src/navigationModel";
const frame = document.querySelector<HTMLIFrameElement>("#portal-frame")!;
const pages = document.querySelector<HTMLSelectElement>("#page")!;
const report = document.querySelector<HTMLPreElement>("#report")!;
const status = document.querySelector<HTMLParagraphElement>("#status")!;
for (const page of portalPages) pages.add(new Option(page, page));
function openPage() {
  const page = pages.value as (typeof portalPages)[number];
  if (!portalPages.includes(page)) return;
  const target = new URL("/demo.html", location.origin);
  target.hash = viewLinkHash({ workspace: "local", mode: "demo", page });
  status.textContent = "Loading illustrative portal.";
  frame.src = target.href;
}
for (const button of document.querySelectorAll<HTMLButtonElement>(
  "[data-width]",
)) {
  button.addEventListener("click", () => {
    const width = Number(button.dataset.width);
    if (![390, 768, 1280].includes(width)) return;
    frame.style.width = String(width) + "px";
    for (const item of document.querySelectorAll("[data-width]"))
      item.setAttribute("aria-pressed", String(item === button));
    status.textContent =
      String(width) +
      "px frame selected. Inspect the portal, then read its rendered layout.";
  });
}
frame.addEventListener("load", () => {
  status.textContent =
    "Demo frame loaded. Inspect the portal, then read its rendered layout.";
});
document.querySelector("#measure")!.addEventListener("click", () => {
  const child = frame.contentWindow;
  const doc = frame.contentDocument;
  if (!child || !doc?.documentElement) return;
  const viewport = doc.documentElement.clientWidth;
  status.textContent = `Measured ${viewport}px demo layout. Results describe this frame, not a physical device.`;
  const dialog = doc.querySelector<HTMLDialogElement>("dialog[open]");
  const bounds = dialog?.getBoundingClientRect();
  const navigation = doc.querySelector<HTMLElement>(".navigation");
  const active = doc.activeElement as HTMLElement | null;
  const focusedBounds = active?.getBoundingClientRect();
  report.textContent = JSON.stringify(
    {
      classification: "Actual frame layout; illustrative demo records",
      inner_width: child.innerWidth,
      client_width: viewport,
      height: child.innerHeight,
      document_scroll_width: doc.documentElement.scrollWidth,
      page_horizontal_overflow: doc.documentElement.scrollWidth > viewport,
      heading: doc.querySelector("main h1")?.textContent ?? null,
      theme: doc.documentElement.dataset.theme,
      navigation: navigation
        ? {
            open: navigation.classList.contains("open"),
            display: child.getComputedStyle(navigation).display,
          }
        : null,
      stage: doc.querySelector<HTMLElement>(".stage")?.dataset.state ?? null,
      focused: active
        ? {
            tag: active.tagName,
            label: active.getAttribute("aria-label"),
            role: active.getAttribute("role"),
            inside_horizontal_viewport:
              !!focusedBounds &&
              focusedBounds.left >= 0 &&
              focusedBounds.right <= viewport,
          }
        : null,
      reduced_motion: child.matchMedia("(prefers-reduced-motion: reduce)")
        .matches,
      running_document_animations: doc
        .getAnimations()
        .filter((animation) => animation.playState === "running").length,
      computed_motion: [
        ".step.active .step-track i",
        ".navigation",
        ".step",
        ".inspector",
        ".architecture-node",
      ].flatMap((selector) => {
        const element = doc.querySelector(selector);
        if (!element) return [];
        const style = child.getComputedStyle(element);
        return [
          {
            selector,
            animation_name: style.animationName,
            animation_duration: style.animationDuration,
            transition_duration: style.transitionDuration,
            scroll_behavior: style.scrollBehavior,
          },
        ];
      }),
      dialog: bounds
        ? {
            left: bounds.left,
            right: bounds.right,
            width: bounds.width,
            inside_viewport: bounds.left >= 0 && bounds.right <= viewport,
          }
        : null,
      demo_label_present: doc.body.innerText.includes("Demo workspace."),
    },
    null,
    2,
  );
});
pages.addEventListener("change", openPage);
openPage();
