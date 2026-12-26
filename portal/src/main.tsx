import { lazy, Suspense } from "react";
import { createRoot } from "react-dom/client";
import { entrance } from "./entry";
import { titles } from "./titles";
import "@fontsource-variable/geist/wght.css";
import "@fontsource-variable/geist-mono";
import "@fontsource-variable/newsreader/opsz.css";
import "@fontsource-variable/newsreader/opsz-italic.css";
import "./style.css";

const { page, address } = entrance(location);
if (address !== location.pathname + location.search + location.hash)
  history.replaceState(null, "", address);
document.title = titles[page];
// Every page has a bundle of its own. A visitor of the home page does not load the portal.
const Home = lazy(() => import("./home/Home"));
const Login = lazy(() => import("./login/Login"));
const App = lazy(() => import("./App"));
createRoot(document.getElementById("root")!).render(
  <Suspense fallback={null}>
    {page === "home" ? (
      <Home />
    ) : page === "login" ? (
      <Login />
    ) : (
      <App demo={page === "demo"} />
    )}
  </Suspense>,
);
