import { ArrowRight, ArrowUpRight } from "lucide-react";
import { useEffect, useState } from "react";
import { authenticate, configured } from "../auth";
import { DemoDoor, SiteFooter, SiteHeader } from "../home/Site";
import { guide, isPublic } from "../repository";
import { StepMark } from "../StepMark";
import { useTheme } from "../theme";
import "./login.css";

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
                <p className="login-note" role="status">
                  <strong>Nobody can sign in here yet.</strong> This site is not
                  connected to a running platform.
                </p>
                <p>
                  Whoever runs it connects the portal to an identity server and
                  to the API, with three public settings.
                </p>
                {isPublic && (
                  <a
                    className="action quiet"
                    href={guide("portal/README.md#connect-a-live-catalog")}
                    target="_blank"
                    rel="noreferrer"
                  >
                    How to connect it <ArrowUpRight size={17} />
                  </a>
                )}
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
