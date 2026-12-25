import type { ReactNode } from "react";
import { Box, Label, Pin, Wire, Zone } from "./drawing";

export type Sheet = {
  no: string;
  tab: string;
  title: string;
  /** What the drawing shows, for everyone who does not see it. */
  summary: string;
  steps: { title: string; text: string }[];
  draw: (step: number) => ReactNode;
};

const system: Sheet = {
  no: "A-101",
  tab: "The system",
  title: "THE WHOLE SYSTEM",
  summary:
    "A request goes from the developer through the platform interface into the catalog, on to a workflow, and from there to Terraform, GitHub and Argo CD. A separate check looks at the public address and writes the result back into the catalog.",
  steps: [
    {
      title: "A developer asks",
      text: "In the portal or on the command line. The sign-in says who it is, and the team decides what they may ask for.",
    },
    {
      title: "The request is saved",
      text: "The request and its delivery go into the database together. From here on it cannot get lost.",
    },
    {
      title: "It is delivered once",
      text: "A dispatcher hands it to a workflow that remembers every step. After a crash it continues where it was.",
    },
    {
      title: "Terraform builds",
      text: "A job in the cluster applies one plan that was checked before. Its role reaches this one service.",
    },
    {
      title: "GitHub makes the image",
      text: "GitHub Actions builds the image and pushes it. No AWS key is stored there, each run signs in for itself.",
    },
    {
      title: "Git says what runs",
      text: "The exact image goes into a branch of its own. Argo CD reads that branch and deploys what it says.",
    },
    {
      title: "Somebody else checks",
      text: "A separate check calls the public address. Only the right answer finishes the request.",
    },
  ],
  draw: (step) => (
    <>
      <Zone
        d="M222 60 H888 V212 H222 Z"
        label="YOUR SERVER"
        x={878}
        y={77}
        end
      />
      <Zone d="M56 248 H379 V334 H56 Z" label="GITHUB" x={72} y={262} />
      <Zone
        d="M394 248 H888 V480 H56 V356 H394 Z"
        label="YOUR AWS ACCOUNT"
        x={878}
        y={262}
        end
      />
      <Wire at={1} step={step} d="M194 171 H240" />
      <Wire at={1} step={step} d="M302 146 V113" />
      <Wire at={2} step={step} d="M363 171 H409" />
      <Wire at={3} step={step} d="M532 171 H578" />
      <Wire at={3} step={step} d="M701 171 H747" />
      <Wire at={5} step={step} d="M809 196 V230 H133 V267" />
      <Wire at={6} step={step} d="M809 196 V230 H302 V267" />
      <Wire at={4} step={step} d="M809 196 V230 H471 V267" />
      <Wire at={5} step={step} d="M133 318 V411" />
      <Wire at={4} step={step} d="M471 318 V411" />
      <Wire at={6} step={step} d="M302 318 V345 H640 V319" />
      <Wire at={6} step={step} d="M701 293 H747" />
      <Wire at={6} step={step} d="M194 437 H216 V380 H790 V319" />
      <Wire at={7} step={step} d="M826 412 V319" />
      <Wire at={7} step={step} d="M701 437 H747" />
      <Wire at={7} step={step} dashed d="M640 462 V498 H906 V46 H471 V145" />
      <Label at={6} step={step} x={226} y={374}>
        IMAGE, BY ITS DIGEST
      </Label>
      <Label at={7} step={step} x={654} y={492}>
        RESULT
      </Label>
      <Box
        at={1}
        step={step}
        x={72}
        y={146}
        name="DEVELOPER"
        note="portal or CLI"
      />
      <Box at={1} step={step} x={241} y={78} h={34} name="KEYCLOAK" />
      <Box
        at={[1, 2]}
        step={step}
        x={241}
        y={146}
        name="PLATFORM API"
        note="FastAPI"
      />
      <Box
        at={[2, 3, 7]}
        step={step}
        x={410}
        y={146}
        name="CATALOG"
        note="PostgreSQL"
      />
      <Box
        at={3}
        step={step}
        x={579}
        y={146}
        name="DISPATCHER"
        note="one delivery"
      />
      <Box
        at={[3, 4, 5, 6]}
        step={step}
        x={748}
        y={146}
        name="WORKFLOW"
        note="Temporal"
      />
      <Box at={5} step={step} x={72} y={268} name="BUILD" note="Actions" />
      <Box
        at={6}
        step={step}
        x={241}
        y={268}
        name="BRANCH"
        note="wanted state"
      />
      <Box
        at={4}
        step={step}
        x={410}
        y={268}
        name="RUNNER JOB"
        note="Terraform"
      />
      <Box at={6} step={step} x={579} y={268} name="ARGO CD" note="reads Git" />
      <Box
        at={[6, 7]}
        step={step}
        x={748}
        y={268}
        name="SERVICE"
        note="Kubernetes"
      />
      <Box at={[5, 6]} step={step} x={72} y={412} name="REGISTRY" note="ECR" />
      <Box
        at={4}
        step={step}
        x={410}
        y={412}
        name="RESOURCES"
        note="of one service"
      />
      <Box at={7} step={step} x={579} y={412} name="CHECK" note="reads only" />
      <Box
        at={7}
        step={step}
        x={748}
        y={412}
        name="PUBLIC URL"
        note="load balancer"
      />
      <Pin at={1} step={step} x={217} y={171} n={1} />
      <Pin at={2} step={step} x={386} y={171} n={2} />
      <Pin at={3} step={step} x={555} y={171} n={3} />
      <Pin at={4} step={step} x={471} y={243} n={4} />
      <Pin at={5} step={step} x={133} y={243} n={5} />
      <Pin at={6} step={step} x={302} y={243} n={6} />
      <Pin at={7} step={step} x={640} y={480} n={7} />
    </>
  ),
};

const pairs = [
  [
    "DEVELOPER",
    "in one team",
    "KEYCLOAK SIGN-IN",
    "PLATFORM API",
    "asks, nothing more",
  ],
  [
    "PLATFORM API",
    "no cloud login",
    "DATABASE ROLE",
    "SAVED REQUESTS",
    "in the catalog",
  ],
  [
    "RUNNER",
    "lives for one job",
    "POD IDENTITY",
    "ONE SERVICE",
    "its state and repository",
  ],
  [
    "PUBLISHER",
    "main branch only",
    "GITHUB OIDC",
    "ONE REPOSITORY",
    "pushes images",
  ],
  [
    "ARGO CD",
    "no AWS role",
    "READ-ONLY KEY",
    "ONE NAMESPACE",
    "deploys what Git says",
  ],
  [
    "REGISTRAR",
    "no other AWS right",
    "POD IDENTITY",
    "TARGET GROUPS",
    "connects a running Pod",
  ],
];
const trust: Sheet = {
  no: "A-201",
  tab: "Who may do what",
  title: "WHO MAY DO WHAT",
  summary:
    "Six identities on the left, each connected to exactly one thing on the right. The developer reaches the platform interface, the interface saves requests, the runner builds one service, the publisher pushes into one repository, Argo CD deploys into one namespace, and the registrar connects running Pods to a load balancer.",
  steps: [
    {
      title: "The developer",
      text: "May ask for a service, a release or a deletion in their own team. That is all. No access to AWS.",
    },
    {
      title: "The platform API",
      text: "May save requests. It has no cloud login, so nobody can reach AWS through it.",
    },
    {
      title: "The runner",
      text: "May create the repository of one service and write one Terraform state. It exists for a single job.",
    },
    {
      title: "The publisher",
      text: "May push images into one repository, and only from the main branch. There is no stored key to steal.",
    },
    {
      title: "Argo CD",
      text: "May read Git and deploy into one namespace. It cannot write to Git and has no AWS role.",
    },
    {
      title: "The registrar",
      text: "May tell a load balancer which Pod is running. It cannot create one or open a port.",
    },
  ],
  draw: (step) => (
    <>
      <Zone d="M60 52 H304 V500 H60 Z" label="WHO" x={76} y={68} />
      <Zone d="M656 52 H900 V500 H656 Z" label="WHAT" x={672} y={68} />
      {pairs.map(([who, limit, how, what, does], i) => {
        const y = 80 + i * 69;
        const near = i < 5 ? 1 : -1;
        return (
          <g key={who}>
            <Wire
              at={i + 1}
              step={step}
              end={false}
              dashed
              tone="stop"
              d={`M288 ${y + 32} L${336} ${y + 32 + near * 26}`}
            />
            {step === i + 1 && (
              <path
                className="cut"
                d={`M331 ${y + 27 + near * 26} l10 10 m0 -10 l-10 10`}
              />
            )}
            <Wire at={i + 1} step={step} d={`M288 ${y + 24} H671`} />
            <Box
              at={i + 1}
              step={step}
              x={76}
              y={y}
              w={212}
              h={48}
              name={who}
              note={limit}
            />
            <Box
              at={i + 1}
              step={step}
              x={672}
              y={y}
              w={212}
              h={48}
              name={what}
              note={does}
            />
            <g className={"tag" + (step === i + 1 ? " on" : "")}>
              <rect x="404" y={y + 13} width="152" height="22" />
              <text x="480" y={y + 27.5} textAnchor="middle">
                {how}
              </text>
            </g>
          </g>
        );
      })}
    </>
  ),
};

const account: Sheet = {
  no: "A-301",
  tab: "In your account",
  title: "IN YOUR AWS ACCOUNT",
  summary:
    "An AWS account with one private network over two zones. Load balancers stand in the public subnets, the machine that runs the services in a private one. The control plane of the cluster, the image registry, the state bucket and the roles are outside the network.",
  steps: [
    {
      title: "Visitors arrive here",
      text: "Each web service has a load balancer of its own, in two zones. It speaks plain HTTP so far.",
    },
    {
      title: "Services run in private",
      text: "The machine has no public address. Only the load balancer may open a connection to a service.",
    },
    {
      title: "There is one way out",
      text: "Requests to the outside leave through one gateway. Traffic to storage takes a direct path.",
    },
    {
      title: "One cluster to start with",
      text: "Kubernetes on a single machine. Its control plane answers only to the operator's address.",
    },
    {
      title: "What a service owns",
      text: "A repository, two roles and its load balancer. All carry its ID, so they can be found and removed together.",
    },
  ],
  draw: (step) => (
    <>
      <Zone
        d="M56 96 H904 V504 H56 Z"
        label="YOUR AWS ACCOUNT"
        x={894}
        y={113}
        end
      />
      <Zone
        d="M92 116 H604 V490 H92 Z"
        label="PRIVATE NETWORK"
        x={594}
        y={132}
        end
      />
      <g className="ground">
        <rect x="108" y="142" width="232" height="112" />
        <rect x="356" y="142" width="232" height="112" />
        <rect x="108" y="270" width="232" height="204" />
        <rect x="356" y="270" width="232" height="204" />
        <text x="116" y="156">
          PUBLIC, ZONE 1
        </text>
        <text x="580" y="156" textAnchor="end">
          PUBLIC, ZONE 2
        </text>
        <text x="116" y="466">
          PRIVATE, ZONE 1
        </text>
        <text x="580" y="466" textAnchor="end">
          PRIVATE, ZONE 2
        </text>
      </g>
      <Wire at={1} step={step} d="M456 82 V167" />
      <Wire at={3} step={step} d="M172 300 V245" />
      <Wire at={3} step={step} d="M124 231 H74 V63 H419" />
      <Wire at={3} step={step} d="M324 344 H616 V351 H671" />
      <Wire at={4} step={step} d="M672 181 H640 V318 H325" />
      <Box
        at={[1, 3]}
        step={step}
        x={420}
        y={44}
        w={160}
        h={38}
        name="THE INTERNET"
      />
      <Box
        at={[1, 5]}
        step={step}
        x={124}
        y={168}
        w={448}
        h={36}
        name="LOAD BALANCER, ONE FOR EACH WEB SERVICE"
      />
      <Box
        at={3}
        step={step}
        x={124}
        y={216}
        w={136}
        h={28}
        name="WAY OUT (NAT)"
      />
      <g className={"part" + (step === 4 || step === 2 ? " on" : "")}>
        <rect x="124" y="300" width="200" height="148" />
        <text className="name" x="135" y="318">
          ONE MACHINE
        </text>
      </g>
      <Wire at={[1, 2]} step={step} d="M296 204 V391" />
      <g className="ghost">
        <rect x="372" y="300" width="200" height="148" />
        <text x="472" y="378" textAnchor="middle">
          ROOM FOR MORE
        </text>
      </g>
      <Box at={2} step={step} x={136} y={330} w={132} h={26} name="ARGO CD" />
      <Box at={2} step={step} x={136} y={361} w={132} h={26} name="REGISTRAR" />
      <Box
        at={[1, 2]}
        step={step}
        x={136}
        y={392}
        w={176}
        h={44}
        name="YOUR SERVICES"
        note="no public address"
      />
      <Box
        at={4}
        step={step}
        x={672}
        y={156}
        w={208}
        name="CLUSTER CONTROL"
        note="EKS, run by AWS"
      />
      <Box
        at={5}
        step={step}
        x={672}
        y={241}
        w={208}
        name="IMAGE REPOSITORY"
        note="one for each service"
      />
      <Box
        at={3}
        step={step}
        x={672}
        y={326}
        w={208}
        name="STATE BUCKET"
        note="keeps every version"
      />
      <Box
        at={5}
        step={step}
        x={672}
        y={411}
        w={208}
        name="TWO ROLES"
        note="one builds, one publishes"
      />
    </>
  ),
};

const recovery: Sheet = {
  no: "A-401",
  tab: "A lost answer",
  title: "WHEN AN ANSWER IS LOST",
  summary:
    "Before each change the intent is saved. If the answer to the change gets lost, the program reads what is really there. If it is exactly its own change, the work goes on. If not, it stops and a person looks.",
  steps: [
    {
      title: "Save first",
      text: "Before anything changes outside, the plan for it is written down, with an ID of its own.",
    },
    {
      title: "Then act",
      text: "The change is sent once. Now the answer can get lost, or the program can die.",
    },
    {
      title: "No answer? Look",
      text: "The same change is never sent again blindly. The program reads what is really there.",
    },
    {
      title: "Is it exactly mine?",
      text: "ID, version and content must match what was saved. Then the work goes on as if nothing had happened.",
    },
    {
      title: "Not sure? Stop",
      text: "Everything stays as it is, with a record of what was seen. A person decides.",
    },
  ],
  draw: (step) => (
    <>
      <Wire at={1} step={step} d="M208 151 H243" />
      <Wire at={2} step={step} d="M380 151 H415" />
      <Wire at={2} step={step} d="M540 151 H583" />
      <Wire at={[2, 4]} step={step} d="M720 151 H751" />
      <Wire at={3} step={step} d="M478 187 V249" />
      <Wire at={3} step={step} d="M478 304 V357" />
      <Wire at={4} step={step} d="M540 394 H652 V179" />
      <Wire at={5} step={step} d="M416 394 H297" />
      <Label at={2} step={step} x={548} y={143}>
        YES
      </Label>
      <Label at={3} step={step} x={487} y={218}>
        NO
      </Label>
      <Label at={4} step={step} x={548} y={386}>
        YES
      </Label>
      <Label at={5} step={step} x={384} y={386}>
        NO
      </Label>
      <Box
        at={1}
        step={step}
        x={72}
        y={124}
        w={136}
        h={54}
        name="SAVE THE PLAN"
        note="in the catalog"
      />
      <Box
        at={2}
        step={step}
        x={244}
        y={124}
        w={136}
        h={54}
        name="CHANGE IT"
        note="AWS, Git, cluster"
      />
      <g className={"part" + (step === 2 || step === 3 ? " on" : "")}>
        <path d="M478 115 L540 151 L478 187 L416 151 Z" />
        <text className="name" x="478" y="155" textAnchor="middle">
          ANSWER?
        </text>
      </g>
      <Box
        at={3}
        step={step}
        x={410}
        y={250}
        w={136}
        h={54}
        name="READ IT BACK"
        note="change nothing"
      />
      <g className={"part" + (step === 4 || step === 5 ? " on" : "")}>
        <path d="M478 358 L540 394 L478 430 L416 394 Z" />
        <text className="name" x="478" y="398" textAnchor="middle">
          MINE?
        </text>
      </g>
      <Box
        at={[2, 4]}
        step={step}
        x={584}
        y={124}
        w={136}
        h={54}
        name="CHECK IT"
        note="see the result"
      />
      <Box
        at={[2, 4]}
        step={step}
        x={752}
        y={124}
        w={136}
        h={54}
        name="RECORD IT"
        note="same request"
      />
      <Box
        at={5}
        step={step}
        x={72}
        y={366}
        w={224}
        h={56}
        name="STOP AND KEEP EVERYTHING"
        note="a person looks at it"
      />
      <g className="aside">
        <text x="72" y="470">
          THE SAME RULE HOLDS FOR EVERY CHANGE:
        </text>
        <text x="72" y="486">
          TERRAFORM, IMAGES, GIT, THE CLUSTER AND EACH STEP OF A DELETION.
        </text>
      </g>
    </>
  ),
};

const rungs = [
  ["NAME TYPED", "Block everyone who could write", "REFUSED BY AWS"],
  ["REFUSED BY AWS", "Archive the branch in Git", "BRANCH ARCHIVED"],
  ["BRANCH ARCHIVED", "Delete the application", "NO PODS LEFT"],
  ["NO PODS LEFT", "Delete the load balancer", "ROUTE GONE"],
  ["ROUTE GONE", "Delete images and repository", "IMAGES GONE"],
  ["IMAGES GONE", "Delete roles and namespace", "ROLES GONE"],
  ["ROLES GONE", "Search for anything left", "NOTHING LEFT"],
];
const removal: Sheet = {
  no: "A-501",
  tab: "Deleting",
  title: "DELETE A SERVICE",
  summary:
    "Seven steps like the rungs of a ladder. Each step starts only when the proof of the step before it is there: block the writers, archive the branch, delete the application, the load balancer, the images and the roles, then search for anything left.",
  steps: [
    {
      title: "Block the writers",
      text: "First nobody may put anything back. AWS has to refuse both the running and the new sessions.",
    },
    {
      title: "Archive the branch",
      text: "Argo CD must not deploy the service again. The history stays under a tag.",
    },
    {
      title: "Delete the application",
      text: "The load balancer lets go of the Pod first. Then Argo CD removes what it deployed.",
    },
    {
      title: "Delete the load balancer",
      text: "With its target groups and its firewall rules. Terraform may delete only what is on the list.",
    },
    {
      title: "Delete the images",
      text: "Only images that the catalog knows. An unknown one stops the deletion.",
    },
    {
      title: "Delete the roles",
      text: "They carried the blocks, so they go last. They are never allowed anything again in between.",
    },
    {
      title: "Search for leftovers",
      text: "A second program lists everything in the account and searches it for this service.",
    },
  ],
  draw: (step) => (
    <>
      <g className="rail">
        <path d="M84 56 V500" />
        <path d="M876 56 V500" />
      </g>
      {rungs.map(([needs, does, proof], i) => {
        const y = 84 + i * 63;
        const state = step === i + 1 ? " on" : step > i + 1 ? " done" : "";
        return (
          <g key={does} className={"rung" + state}>
            <path
              className="line"
              d={`M84 ${y} H150 M162 ${y} H330 M604 ${y} H770 M798 ${y} H876`}
            />
            <path
              className="contact"
              d={`M150 ${y - 12} V${y + 12} M162 ${y - 12} V${y + 12}`}
            />
            {state && <path className="closed" d={`M150 ${y} H162`} />}
            <circle className="coil" cx="784" cy={y} r="14" />
            <text className="number" x="784" y={y + 4} textAnchor="middle">
              {i + 1}
            </text>
            <rect x="330" y={y - 19} width="274" height="38" />
            <text className="name" x="467" y={y + 4} textAnchor="middle">
              {does.toUpperCase()}
            </text>
            <text className="note" x="174" y={y - 8}>
              {needs}
            </text>
            <text className="note" x="760" y={y - 8} textAnchor="end">
              {proof}
            </text>
          </g>
        );
      })}
    </>
  ),
};

export const sheets: Sheet[] = [system, trust, account, recovery, removal];
