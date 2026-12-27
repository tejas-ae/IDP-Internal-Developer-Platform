import { Check, X } from "lucide-react";
import type { ReactNode } from "react";
import { guideOf, guideSteps } from "./guide";
import type { Run } from "./run";
import { stageAt } from "./run";
import { demo } from "./store";
import type { Demo } from "./store";

type Change = "release" | "delete" | "database";
/** Eight steps through the whole life of a service. It ticks them off by itself and always says what comes next. */
export function DemoGuide({
  played,
  run,
  mayChange,
  onNew,
  onPlan,
  onOpen,
  onPush,
  onChange,
  onProposal,
  onStartOver,
}: {
  played: Demo;
  /** The request that is on the page right now. */
  run?: Run;
  mayChange: (kind: Change, service: string) => boolean;
  onNew: () => void;
  onPlan: () => void;
  onOpen: (service: string) => void;
  onPush: (service: string) => void;
  onChange: (kind: Change, service: string) => void;
  /** Look at what the agent asks for. */
  onProposal: (id: string) => void;
  onStartOver: () => void;
}) {
  const { step, target, underWay } = guideOf(played);
  const current = guideSteps[step];
  const asks = played.world.proposals?.find((one) => !one.decision);
  const request = (
    <button className="primary" onClick={onNew}>
      New service
    </button>
  );
  const change = (kind: Change, word: string) => {
    if (underWay) return null;
    if (!target) return request;
    const free = mayChange(kind, target.id);
    return (
      <button
        className="primary"
        disabled={!free}
        title={free ? undefined : "Its last request is still at work"}
        onClick={() => onChange(kind, target.id)}
      >
        {word} {target.name}
      </button>
    );
  };
  const actions: ReactNode[] = [
    request,
    run && stageAt(run, played.now).stage === "plan" ? (
      <button className="primary" onClick={onPlan}>
        Read the plan
      </button>
    ) : (
      played.world.clock.speed === 1 && (
        <button onClick={() => demo.speed(10)}>10 times as fast</button>
      )
    ),
    target ? (
      <button className="primary" onClick={() => onOpen(target.id)}>
        Open {target.name}
      </button>
    ) : (
      request
    ),
    change("release", "Release"),
    !target
      ? request
      : !underWay && (
          <button className="primary" onClick={() => onPush(target.id)}>
            Push to {target.name}
          </button>
        ),
    change("database", "Choose a database for"),
    asks ? (
      <button className="primary" onClick={() => onProposal(asks.id)}>
        Look at it
      </button>
    ) : (
      <button className="primary" onClick={() => demo.agentAsks()}>
        Let it ask
      </button>
    ),
    change("delete", "Delete"),
    <button onClick={onStartOver}>Start over</button>,
  ];
  return (
    <section className="guide" aria-label="Try it yourself">
      <ol>
        {guideSteps.map(({ title }, i) => (
          <li
            key={title}
            className={i < step ? "done" : i === step ? "current" : undefined}
            aria-current={i === step ? "step" : undefined}
          >
            <i aria-hidden="true">
              {i < step ? <Check size={14} strokeWidth={2.6} /> : i + 1}
            </i>
            {title}
            {i < step && <span className="unseen">, done</span>}
          </li>
        ))}
      </ol>
      <div key={step}>
        <p role="status">
          {current ? (
            current.text
          ) : (
            <>
              <strong>That was the whole life of a service.</strong> You can
              also request a database and approve its plan, or stop a deletion
              halfway and let it continue.
            </>
          )}
        </p>
        {actions[step]}
      </div>
      <button
        className="icon-btn"
        aria-label="Hide the guide"
        title="Hide the guide"
        onClick={() => demo.guide(false)}
      >
        <X size={18} strokeWidth={1.7} />
      </button>
    </section>
  );
}
