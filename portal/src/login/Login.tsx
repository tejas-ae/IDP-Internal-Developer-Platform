import { ArrowRight } from "lucide-react";
import { useEffect, useState } from "react";
import { authenticate, configured } from "../auth";
import { demoPath } from "../entry";
import { DemoDoor, SiteFooter, SiteHeader } from "../home/Site";
import { StepMark } from "../StepMark";
import { isPublic, repository } from "../repository";
import { useTheme } from "../theme";
import { Glide } from "../ui";
import "./login.css";

/** What somebody learns who knocks at a closed door. */
export function Closed() {
  return (
    <div className="closed" role="alert">
      <strong>Sign-in is switched off at the moment.</strong>
      <p>
        This platform is not open to the public
        {isPublic ? (
          <>
            , but <a href={repository}>its source code</a> is
          </>
        ) : (
          ", and its repository is currently private"
        )}
        . Nothing you typed was sent or saved.
      </p>
      <p>
        <a href={demoPath}>The demo</a> shows all of it without an account.
      </p>
    </div>
  );
}
/**
 * The way in where no platform is connected, for example on the public site. It never looks at what somebody
 * types. Both fields are empty again before the answer comes.
 */
function ClosedSignIn() {
  const [state, setState] = useState<"open" | "checking" | "closed">("open");
  useEffect(() => {
    if (state !== "checking") return;
    // About as long as a sign-in takes. There is nothing to wait for.
    const id = setTimeout(() => setState("closed"), 700);
    return () => clearTimeout(id);
  }, [state]);
  return (
    <form
      className="sign-in"
      onSubmit={(event) => {
        event.preventDefault();
        event.currentTarget.reset();
        setState("checking");
      }}
    >
      <Glide>
        <label>
          Email
          <input
            type="email"
            required
            autoComplete="off"
            placeholder="you@company.com"
          />
        </label>
        <label>
          Password
          <input type="password" required autoComplete="off" />
        </label>
        <button className="action" disabled={state === "checking"}>
          {state === "checking" ? "Signing you in…" : "Sign in"}
          {state !== "checking" && <ArrowRight size={17} />}
        </button>
        {state === "closed" ? (
          <Closed />
        ) : (
          <p className="small-print">
            For the team that works with this platform.
          </p>
        )}
      </Glide>
    </form>
  );
}

/**
 * The way in for people with an account. It has its own address, and it stands in front of the portal as long as
 * nobody is signed in.
 */
export default function Login({
  message = "",
  arriving = false,
  onSignIn = () => authenticate(true),
}: {
  /** Why somebody is here again, for example because the session has ended. */
  message?: string;
  /** The identity server has sent somebody back, and the answer is being checked. */
  arriving?: boolean;
  onSignIn?: () => Promise<unknown>;
}) {
  const [theme, toggleTheme] = useTheme();
  const [leaving, setLeaving] = useState(false);
  const [problem, setProblem] = useState("");
  useEffect(() => {
    // Whoever comes back with the browser's own button finds this page as they left it.
    const back = () => setLeaving(false);
    addEventListener("pageshow", back);
    return () => removeEventListener("pageshow", back);
  }, []);
  const busy = leaving || arriving;
  const shown = problem || message;
  return (
    <div className="home login">
      <a className="skip" href="#start">
        Skip to content
      </a>
      <SiteHeader page="login" theme={theme} onTheme={toggleTheme} />
      <main id="start">
        <section aria-labelledby="login-title">
          <div>
            <p className="number">Sign in</p>
            <h1 id="login-title">
              Open <em>your platform.</em>
            </h1>
            {configured() ? (
              <>
                <p>
                  Your services, your requests and what runs on AWS. Everything
                  you do behind this door is real.
                </p>
                {shown && (
                  <p className="login-note" role="alert">
                    {shown}
                  </p>
                )}
                <button
                  className="action"
                  disabled={busy}
                  onClick={() => {
                    setProblem("");
                    setLeaving(true);
                    onSignIn()
                      .catch(() =>
                        setProblem(
                          "The sign-in page could not be reached. Try again in a moment.",
                        ),
                      )
                      .finally(() => setLeaving(false));
                  }}
                >
                  {arriving
                    ? "Signing you in…"
                    : leaving
                      ? "Opening the sign-in page…"
                      : "Continue to sign-in"}
                  {!busy && <ArrowRight size={17} />}
                </button>
                <p className="small-print">
                  You enter your name and password at the identity server of
                  your organization. This site never sees them.
                </p>
              </>
            ) : (
              <>
                <p>
                  Your services, your requests and what runs in your account.
                </p>
                <ClosedSignIn />
              </>
            )}
          </div>
        </section>
        <aside aria-label="Without an account">
          <div className="pattern" aria-hidden="true">
            {[0, 1, 2, 3, 4, 5].map((step) => (
              <StepMark key={step} step={step} state="complete" />
            ))}
          </div>
          <ul className="doors">
            <DemoDoor />
          </ul>
        </aside>
      </main>
      <SiteFooter />
    </div>
  );
}
