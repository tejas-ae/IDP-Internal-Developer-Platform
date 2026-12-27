import { ArrowRight } from "lucide-react";
import { useEffect } from "react";
import type { ReactNode } from "react";
import { demoPath, loginPath } from "../entry";
import { answered, costs, created, owned, released, removed } from "../facts";
import { useSeen } from "../motion";
import { useTheme } from "../theme";
import { isPublic, repository } from "../repository";
import { maker } from "../titles";
import { Timeline, Trace } from "./charts";
import { StepMark } from "../StepMark";
import { Line } from "./Line";
import { DemoDoor, LoginDoor, SiteFooter, SiteHeader } from "./Site";
import { Studio } from "./Studio";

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
const asking = [
  [
    "It asks",
    "A new service, a release, a database for your app. It says why, and nothing starts.",
  ],
  [
    "You read",
    "Line by line what would happen, what it costs, and the code that would go online.",
  ],
  [
    "You decide",
    "In the portal, with one click. Your yes counts for exactly what you have read.",
  ],
  [
    "It learns the truth",
    "It may call something done only after a separate check has said so.",
  ],
];
const refused = [
  ["Confirm its own proposal", "There is no tool for it"],
  ["Delete a service", "Only a person can"],
  ["Use its sign-in anywhere else", "Refused"],
  ["See an AWS key or a password", "There is none to see"],
  ["Go on after you switch it off", "It stops at once"],
];

function Section({
  id,
  label,
  title,
  tone,
  children,
}: {
  id: string;
  label: string;
  title: ReactNode;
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
        <p className="number">{label}</p>
        <h2 id={id + "-title"}>{title}</h2>
        {children}
      </div>
    </section>
  );
}

export default function Home() {
  const [theme, toggleTheme] = useTheme();
  useEffect(() => {
    // The browser looks for the place in the address before this page exists.
    document.getElementById(location.hash.slice(1))?.scrollIntoView();
  }, []);
  const minutes = Math.round(
    created.steps.reduce((sum, step) => sum + step.seconds, 0) / 60,
  );
  const parts = Object.values(owned).reduce((sum, count) => sum + count, 0);
  return (
    <div className="home">
      <a className="skip" href="#start">
        Skip to content
      </a>
      <SiteHeader page="home" theme={theme} onTheme={toggleTheme} />
      <main id="start">
        <div className="hero">
          <div className="wide">
            <div className="opening">
              <div>
                <p className="number">Developer platform</p>
                <h1>
                  One request in.
                  <br />
                  <em>A running service out.</em>
                </h1>
                <p>
                  A free developer platform for your own AWS account. It builds
                  your app from GitHub, checks the result and keeps a record of
                  every step.
                </p>
              </div>
              <ul className="doors" aria-label="Two ways in">
                <DemoDoor />
                <LoginDoor />
              </ul>
            </div>
            <Line minutes={minutes} />
          </div>
        </div>

        <Section
          id="architecture"
          label="Architecture"
          title={
            <>
              The whole platform in <em>five drawings.</em>
            </>
          }
        >
          <Studio />
        </Section>

        <Section
          id="how-it-works"
          label="How it works"
          title={
            <>
              From a request to a running service in <em>{minutes} minutes.</em>
            </>
          }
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
          id="agents"
          label="Coding agents"
          title={
            <>
              An agent may ask for everything <em>and decide nothing.</em>
            </>
          }
        >
          <div className="panels">
            <div>
              <p className="caption">
                <span>How an agent puts your app online</span>
              </p>
              <ol className="records rules">
                {asking.map(([title, text], index) => (
                  <li key={title}>
                    <b>{"0" + (index + 1)}</b>
                    <h3>{title}</h3>
                    <p>{text}</p>
                  </li>
                ))}
              </ol>
            </div>
            <div>
              <p className="caption">
                <span>What it cannot do</span>
              </p>
              <dl className="after">
                {refused.map(([what, answer]) => (
                  <div key={what}>
                    <dt>{what}</dt>
                    <dd>{answer}</dd>
                  </div>
                ))}
              </dl>
            </div>
          </div>
        </Section>

        <Section
          id="recovery"
          label="When something breaks"
          title={
            <>
              It expects <em>answers to get lost.</em>
            </>
          }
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
          label="Deleting a service"
          title={
            <>
              Deleted means that <em>a search found nothing.</em>
            </>
          }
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
          label="What you need"
          title={
            <>
              Your server, your Git, <em>your AWS account.</em>
            </>
          }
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
          <StepMark step={4} state="complete" />
          <div className="wide">
            <h2 id="try-it-title">
              See it run, <em>then make it yours.</em>
            </h2>
            <div className="try">
              <div>
                <p>
                  The demo runs in your browser. It needs no AWS account, no
                  database and no sign-in, and it costs nothing.
                </p>
                <div className="actions">
                  <a className="action" href={demoPath}>
                    Start the demo <ArrowRight size={17} />
                  </a>
                  <a className="action quiet" href={loginPath}>
                    Sign in
                  </a>
                </div>
              </div>
              {isPublic && (
                <div>
                  <p>Or start the same on your own machine:</p>
                  <pre tabIndex={0} aria-label="Commands to start the demo">
                    <code>{`git clone ${repository}.git
cd IDP-Internal-Developer-Platform/portal
npm ci && npm run dev`}</code>
                  </pre>
                </div>
              )}
            </div>
            <dl className="title-block">
              <div>
                <dt>Designed and built by</dt>
                <dd>{maker.name}</dd>
              </div>
              <div>
                <dt>Questions and ideas</dt>
                <dd>
                  <a href={maker.link}>{maker.handle}</a>
                </dd>
              </div>
              <div>
                <dt>License</dt>
                <dd>Apache 2.0</dd>
              </div>
              <div>
                <dt>Tested on AWS</dt>
                <dd>{created.day}</dd>
              </div>
            </dl>
          </div>
        </section>
      </main>
      <SiteFooter>
        <p>The times are single runs from {created.day}, not a promise.</p>
      </SiteFooter>
    </div>
  );
}
