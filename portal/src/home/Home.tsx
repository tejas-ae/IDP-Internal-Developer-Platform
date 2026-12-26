import { ArrowRight, Moon, Sun } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { portalPath } from "../entry";
import { Timeline, Trace } from "./charts";
import { answered, costs, created, owned, released, removed } from "./facts";
import { Line } from "./Line";
import { useSeen } from "../motion";
import { Studio } from "./Studio";
import "./home.css";

const repository =
  "https://github.com/tejas-ae/IDP-Internal-Developer-Platform";
const guide = (path: string) => `${repository}/blob/main/${path}`;
const leaves = [
  "What the plan was allowed to create, and what it created",
  "An identity that can push images for this service only",
  "The commit, the run on GitHub and the digest of the image",
  "The commit in Git that says which image runs",
  "The public address and what stands behind it",
  "The answer of the service, with its version",
];

const rules = [
  [
    "Nothing runs twice",
    "Every change has an ID of its own. Whoever asks again gets the first answer.",
  ],
  [
    "It looks before it repeats",
    "After a crash the platform reads what really exists. Only then does it go on.",
  ],
  [
    "Unclear means stop",
    "If it cannot tell what happened, it changes nothing more and says why.",
  ],
];

const after = [
  ["Resources in AWS", "0"],
  ["Objects in the cluster", "0"],
  ["Delivery branch in Git", "Archived"],
  ["History and backups", "Kept"],
  ["The other two services", "Healthy"],
];
const longest = Math.max(...removed.parts.map((part) => part.seconds));

function Section({
  id,
  no,
  label,
  title,
  tone,
  children,
}: {
  id: string;
  no: string;
  label: string;
  title: string;
  tone?: string;
  children: ReactNode;
}) {
  // It comes in once, when somebody gets there.
  const [ref, seen] = useSeen<HTMLElement>(0.12);
  return (
    <section
      id={id}
      ref={ref}
      className={[tone, seen ? "seen" : "ahead"].filter(Boolean).join(" ")}
      aria-labelledby={id + "-title"}
    >
      <div className="wide">
        <p className="number">
          <b>{no}</b>
          {label}
        </p>
        <h2 id={id + "-title"}>{title}</h2>
        {children}
      </div>
    </section>
  );
}

export default function Home() {
  const [theme, setTheme] = useState(
    () => localStorage.getItem("idp.portal.theme") || "dark",
  );
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("idp.portal.theme", theme);
  }, [theme]);
  const minutes = Math.round(
    created.steps.reduce((sum, step) => sum + step.seconds, 0) / 60,
  );
  const parts = Object.values(owned).reduce((sum, count) => sum + count, 0);
  return (
    <div className="home">
      <a className="skip" href="#start">
        Skip to content
      </a>
      <header>
        <div className="wide">
          <a className="brand" href="/" aria-label="IDP, home page">
            IDP
            <i aria-hidden="true" />
          </a>
          <nav aria-label="Home page">
            <a href="#architecture">Architecture</a>
            <a href="#how-it-works">How it works</a>
            <a href="#recovery">Recovery</a>
            <a href="#removal">Deleting</a>
            <a href="#ownership">What you need</a>
          </nav>
          <button
            className="theme"
            aria-label={
              theme === "dark"
                ? "Switch to light theme"
                : "Switch to dark theme"
            }
            onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
          >
            {theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
          </button>
          <a className="action" href={portalPath}>
            Dashboard
          </a>
        </div>
      </header>
      <main id="start">
        <div className="hero">
          <div className="wide">
            <h1>
              One request in.
              <br />A running service out.
            </h1>
            <p>
              A free developer platform for your own AWS account. It builds your
              app from GitHub, checks the result and keeps a record of every
              step.
            </p>
            <div className="actions">
              <a className="action" href={portalPath}>
                Open the dashboard <ArrowRight size={17} />
              </a>
              <a className="action quiet" href="#how-it-works">
                See how it works
              </a>
            </div>
            <Line minutes={minutes} />
          </div>
        </div>

        <Section
          id="architecture"
          no="1.0"
          label="Architecture"
          title="The whole platform in five drawings."
        >
          <Studio />
        </Section>

        <Section
          id="how-it-works"
          no="2.0"
          label="How it works"
          title={`From a request to a running service in ${minutes} minutes.`}
        >
          <div className="panels">
            <figure>
              <figcaption>
                <b>{created.service}</b>
                <span>Created {created.day}</span>
              </figcaption>
              <Timeline />
            </figure>
            <div>
              <p className="caption">
                <span>What each step leaves behind</span>
              </p>
              <ol className="records">
                {created.steps.map((step, index) => (
                  <li key={step.name}>
                    <b>{"0" + (index + 1)}</b>
                    <h3>{step.name}</h3>
                    <span>{step.seconds} s</span>
                    <p>{leaves[index]}</p>
                  </li>
                ))}
              </ol>
            </div>
          </div>
          <div className="pair">
            <div>
              <h3>It runs your own code</h3>
              <p>
                Name a GitHub repository with a Dockerfile. The app is built and
                tried out where it cannot reach AWS. Nothing is created before
                it has answered. If you like, every push goes online by itself,
                and a version that does not work is taken back.
              </p>
            </div>
            <div>
              <h3>Nobody types a command</h3>
              <p>
                A small program watches for new requests and carries them out,
                within a limit that you set. It works while somebody is signed
                in to AWS.
              </p>
            </div>
            <div>
              <h3>The next version is faster</h3>
              <p>
                A release keeps the address, the roles and the repository. Only
                the image changes. From the request to the checked result it
                took {released.seconds} seconds. During another one, the service
                was asked {answered.requests} times and always answered.
              </p>
            </div>
          </div>
        </Section>

        <Section
          id="recovery"
          no="3.0"
          label="When something breaks"
          title="It expects answers to get lost."
          tone="tint"
        >
          <div className="panels">
            <figure>
              <figcaption>
                <b>A worker stopped during a release</b>
                <span>{created.day}</span>
              </figcaption>
              <Trace />
            </figure>
            <div>
              <p className="caption">
                <span>The three rules behind it</span>
              </p>
              <ol className="records rules">
                {rules.map(([title, text], index) => (
                  <li key={title}>
                    <b>{"0" + (index + 1)}</b>
                    <h3>{title}</h3>
                    <p>{text}</p>
                  </li>
                ))}
              </ol>
            </div>
          </div>
        </Section>

        <Section
          id="removal"
          no="4.0"
          label="Deleting a service"
          title="Deleted means that a search found nothing."
        >
          <div className="panels">
            <div>
              <p className="caption">
                <b>{created.service}</b>
                <span>Deleted {created.day}</span>
              </p>
              <ol className="bars">
                {removed.parts.map(({ name, seconds }) => (
                  <li key={name}>
                    <span>{name}</span>
                    <i
                      aria-hidden="true"
                      style={{ width: `${(seconds / longest) * 100}%` }}
                    />
                    <b>{seconds} s</b>
                  </li>
                ))}
              </ol>
            </div>
            <div>
              <p className="caption">
                <span>After the last step</span>
              </p>
              <dl className="after">
                {after.map(([what, answer]) => (
                  <div key={what}>
                    <dt>{what}</dt>
                    <dd>{answer}</dd>
                  </div>
                ))}
              </dl>
            </div>
          </div>
          <div className="pair">
            <div>
              <h3>Blocked before anything is deleted</h3>
              <p>
                Nobody can put a deleted part back. AWS has to refuse everyone
                who could write to the service, in their running sessions and in
                new ones.
              </p>
            </div>
            <div>
              <h3>Killed halfway, on purpose</h3>
              <p>
                The program was ended while it deleted the application. Started
                again, it went on at the same place, and no step ran twice.
              </p>
            </div>
          </div>
        </Section>

        <Section
          id="ownership"
          no="5.0"
          label="What you need"
          title="Your server, your Git, your AWS account."
        >
          <div className="owners">
            <div>
              <h3>On your server</h3>
              <ul>
                <li>Portal and API</li>
                <li>Keycloak for the sign-in</li>
                <li>PostgreSQL for requests and history</li>
                <li>Temporal for the workflows</li>
              </ul>
            </div>
            <div>
              <h3>In your GitHub</h3>
              <ul>
                <li>The source of your services</li>
                <li>Tests and image builds</li>
                <li>One branch that says what runs</li>
                <li>No stored AWS keys</li>
              </ul>
            </div>
            <div>
              <h3>In your AWS account</h3>
              <ul>
                <li>One Kubernetes cluster</li>
                <li>{parts} resources for each web service</li>
                <li>Every version of the Terraform state</li>
                <li>Roles that reach one service each</li>
              </ul>
            </div>
          </div>
          <dl className="terms">
            <div>
              <dt>The platform</dt>
              <dd>Free, Apache License 2.0</dd>
            </div>
            <div>
              <dt>AWS, for the platform</dt>
              <dd>About ${costs.platformPerDay} a day</dd>
            </div>
            <div>
              <dt>AWS, for each web service</dt>
              <dd>About ${costs.servicePerMonth} a month</dd>
            </div>
            <div>
              <dt>Limits today</dt>
              <dd>One region, one machine, plain HTTP</dd>
            </div>
          </dl>
        </Section>

        <section id="try-it" className="flat" aria-labelledby="try-it-title">
          <div className="wide">
            <h2 id="try-it-title">Try it without an account.</h2>
            <div className="try">
              <p>
                The demo runs in your browser with example services. It needs no
                AWS account, no database and no sign-in.
              </p>
              <pre tabIndex={0} aria-label="Commands to start the demo">
                <code>{`git clone ${repository}.git
cd IDP-Internal-Developer-Platform/portal
npm ci && npm run dev`}</code>
              </pre>
            </div>
            <a className="action" href={portalPath}>
              Open the dashboard <ArrowRight size={17} />
            </a>
          </div>
        </section>
      </main>
      <footer>
        <div className="wide">
          <a className="brand" href="/" aria-label="IDP, home page">
            IDP
            <i aria-hidden="true" />
          </a>
          <nav aria-label="More">
            <a href={portalPath}>Dashboard</a>
            <a href={guide("docs/AWS_INSTALL.md")}>Install guide</a>
            <a href={guide("docs/ARCHITECTURE.md")}>Architecture</a>
            <a href={guide("docs/EVIDENCE.md")}>Evidence</a>
            <a href={repository}>Source</a>
          </nav>
          <p>The times are single runs from {created.day}, not a promise.</p>
        </div>
      </footer>
    </div>
  );
}
