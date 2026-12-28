import type { scenes } from "../plan/scenes";

/** The documentation of the site. Its words are the files in docs/, so GitHub and the site say the same. */
export const groups = [
  "Start here",
  "Use it",
  "Understand it",
  "Run it",
] as const;
export type Page = {
  /** Its address is /docs/SLUG/. The first page has none. */
  slug: string;
  file: string;
  title: string;
  /** One line for the overview, for search engines and for whoever shares the link. */
  text: string;
  group: (typeof groups)[number];
  /** The drawing at the top. On GitHub, its picture stands there. */
  scene?: keyof typeof scenes;
  /** What the small drawing in the overview shows, if the page has none of its own. */
  sketch: [scene: keyof typeof scenes, step: number];
};
export const pages: Page[] = [
  {
    slug: "how-it-works",
    file: "ARCHITECTURE",
    title: "How it works",
    text: "The way of a request through your server, GitHub and your AWS account.",
    group: "Start here",
    scene: "platform",
    sketch: ["platform", 6],
  },
  {
    slug: "install",
    file: "AWS_INSTALL",
    title: "Install",
    text: "From an empty AWS account to a running platform in 24 commands.",
    group: "Start here",
    scene: "install",
    sketch: ["install", 5],
  },
  {
    slug: "services",
    file: "SERVICE_TEMPLATES",
    title: "Kinds of services",
    text: "The six kinds that you can ask for, what they cost, and how to add another one.",
    group: "Use it",
    scene: "kinds",
    sketch: ["kinds", 4],
  },
  {
    slug: "requests",
    file: "SERVICE_REQUESTS",
    title: "Requests",
    text: "What happens after you have asked, and why something waits.",
    group: "Use it",
    scene: "requests",
    sketch: ["requests", 5],
  },
  {
    slug: "own-apps",
    file: "OWN_APPS",
    title: "Your own app",
    text: "From a GitHub repository to a public address, with every push.",
    group: "Use it",
    scene: "apps",
    sketch: ["apps", 4],
  },
  {
    slug: "databases",
    file: "DATABASES",
    title: "Databases",
    text: "A database for your app, without a password that somebody copies.",
    group: "Use it",
    scene: "databases",
    sketch: ["databases", 4],
  },
  {
    slug: "agents",
    file: "CODING_AGENTS",
    title: "Coding agents",
    text: "Let an agent ask, and decide yourself.",
    group: "Use it",
    scene: "agents",
    sketch: ["agents", 3],
  },
  {
    slug: "deleting",
    file: "DELETING",
    title: "Deleting",
    text: "What goes, what stays, and how the platform proves it.",
    group: "Use it",
    scene: "deleting",
    sketch: ["deleting", 2],
  },
  {
    slug: "recovery",
    file: "RECOVERY",
    title: "When something breaks",
    text: "Lost answers, killed programs, and when a person is called.",
    group: "Understand it",
    scene: "recovery",
    sketch: ["recovery", 3],
  },
  {
    slug: "access",
    file: "ACCESS",
    title: "Who may do what",
    text: "Every identity, and the one door that it opens.",
    group: "Understand it",
    scene: "identities",
    sketch: ["identities", 3],
  },
  {
    slug: "measured",
    file: "MEASUREMENTS",
    title: "Measured",
    text: "How long everything takes, with the reports.",
    group: "Understand it",
    scene: "times",
    sketch: ["times", 1],
  },
  {
    slug: "operate",
    file: "OPERATIONS",
    title: "Operate",
    text: "Updates, health, costs, and the site on a host of your own.",
    group: "Run it",
    sketch: ["platform", 7],
  },
  {
    slug: "develop",
    file: "DEVELOPMENT",
    title: "Develop",
    text: "The code, the tests, and a platform on your own machine.",
    group: "Run it",
    sketch: ["install", 1],
  },
  {
    slug: "status",
    file: "STATUS",
    title: "Status",
    text: "What is finished, what is open, and what a whole company needs first.",
    group: "Run it",
    sketch: ["install", 8],
  },
];
export const overview = {
  title: "Documentation",
  text: "Install, use and understand the platform. Every page has a drawing that explains itself.",
};
export const docsPath = "/docs/";
export const addressOf = (page: Page) => `${docsPath}${page.slug}/`;
/** The page at an address. Null is the overview, also for an address that does not exist. */
export const pageAt = (pathname: string): Page | null =>
  pages.find((page) => (pathname + "/").startsWith(addressOf(page))) ?? null;
