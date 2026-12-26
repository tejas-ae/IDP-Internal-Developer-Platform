import { lazy, Suspense } from "react";
import { createRoot } from "react-dom/client";
import { portalAddress } from "./entry";
import "@fontsource-variable/mona-sans/standard.css";
import "@fontsource-variable/geist-mono";
import "./style.css";

const address = portalAddress(location);
if (address) history.replaceState(null, "", address);
// Two pages, two bundles. A visitor of the home page does not load the portal.
const Page = address
  ? lazy(() => import("./App"))
  : lazy(() => import("./home/Home"));
createRoot(document.getElementById("root")!).render(
  <Suspense fallback={null}>
    <Page />
  </Suspense>,
);
