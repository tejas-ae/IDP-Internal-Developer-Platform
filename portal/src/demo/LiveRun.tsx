import {
  Archive,
  Box,
  CircleStop,
  Container,
  Database,
  FileLock,
  GitBranch,
  Globe,
  Hammer,
  History,
  IdCard,
  Inbox,
  KeyRound,
  Link2,
  Lock,
  LockKeyhole,
  Network,
  RefreshCw,
  Server,
  ShieldCheck,
  SquareDashed,
  Terminal,
  UserCheck,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { useEffect, useRef } from "react";
import { clockOf } from "./format";
import { partsAt, progressAt } from "./run";
import type { Entry, PartState, Run } from "./run";
import { timingOf } from "./script";

const icons: Record<string, LucideIcon> = {
  build: Hammer,
  branch: GitBranch,
  runner: KeyRound,
  repository: Container,
  publisher: KeyRound,
  balancer: Network,
  namespace: SquareDashed,
  app: RefreshCw,
  policy: ShieldCheck,
  pod: Box,
  binding: Link2,
  address: Globe,
  aws_sqs_queue: Inbox,
  aws_db_subnet_group: Network,
  aws_security_group: ShieldCheck,
  aws_db_instance: Database,
  aws_s3_bucket: Archive,
  aws_s3_bucket_ownership_controls: UserCheck,
  aws_s3_bucket_public_access_block: Lock,
  aws_s3_bucket_server_side_encryption_configuration: LockKeyhole,
  aws_s3_bucket_versioning: History,
  aws_s3_bucket_policy: FileLock,
  aws_iam_role: KeyRound,
  aws_iam_role_policy_attachment: Terminal,
  aws_iam_instance_profile: IdCard,
  aws_instance: Server,
};
/** The state is never only a color. What exists shows what it is, everything else says what happens to it. */
const words: Record<PartState, string> = {
  planned: "Not there yet",
  making: "Being created",
  there: "",
  changing: "Being replaced",
  removing: "Being deleted",
  gone: "Deleted",
};
/** What belongs together stands in one column. */
const columns = [
  ["GitHub", "AWS account"],
  ["Cluster", "Internet"],
];

/** What exists of a service at one moment. It fills up while a service is created and empties while it is deleted. */
function Infrastructure({ run, at }: { run: Run; at: number }) {
  const parts = partsAt(run, at);
  return (
    <div className="infra" role="group" aria-label="Infrastructure">
      {columns.map((places) => {
        const shown = places.filter((place) =>
          parts.some((part) => part.where === place),
        );
        return (
          shown.length > 0 && (
            <div key={places[0]}>
              {shown.map((place) => {
                const mine = parts.filter((part) => part.where === place);
                const there = mine.filter((part) =>
                  ["there", "changing", "removing"].includes(part.state),
                ).length;
                return (
                  <section key={place}>
                    <h3>
                      {place}
                      <small>
                        {there} of {mine.length}
                      </small>
                    </h3>
                    <ul>
                      {mine.map(({ id, name, note, state }) => {
                        const Icon = icons[id.split(".")[0]] ?? Box;
                        return (
                          <li key={id} className={state}>
                            <Icon size={19} strokeWidth={1.7} />
                            <span>
                              <strong>{name}</strong>
                              <small>{words[state] || note}</small>
                            </span>
                          </li>
                        );
                      })}
                    </ul>
                  </section>
                );
              })}
            </div>
          )
        );
      })}
    </div>
  );
}

/** Behind the scenes: what is written while a request is carried out, and what exists because of it. */
export function LiveRun({
  run,
  at,
  log,
  active,
  onStop,
}: {
  run: Run;
  at: number;
  log: Entry[];
  /** Something is at work right now. */
  active: boolean;
  /** Null where the platform could not continue. */
  onStop: (() => void) | null;
}) {
  const list = useRef<HTMLOListElement>(null);
  const request = run.request.id;
  useEffect(() => {
    // Another request is opened where it is now, at its end.
    list.current?.scrollTo({ top: list.current.scrollHeight });
  }, [request]);
  useEffect(() => {
    // New lines come at the end. Whoever has scrolled up to read is left alone.
    const box = list.current;
    if (box && box.scrollHeight - box.scrollTop - box.clientHeight < 120)
      box.scrollTop = box.scrollHeight;
  }, [log.length]);
  const { done, total } = progressAt(run, at);
  const { report, steps } = timingOf(run.service, run.request);
  return (
    <section
      className="panel live-run"
      id="behind"
      aria-label="Behind the scenes"
    >
      <div className="panel-head">
        <div>
          <h2>Behind the scenes</h2>
          <p className="muted">
            {steps
              ? "The steps and their seconds are those of a recorded run on AWS."
              : report
                ? "From the approved plan on, it takes as long as a recorded run on AWS."
                : "This kind has not run on AWS yet, so its seconds are an estimate."}
          </p>
        </div>
        <div className="run-time">
          {onStop && (
            <button
              title="What happens if the program ends right now?"
              onClick={onStop}
            >
              <CircleStop size={16} />
              Stop it halfway
            </button>
          )}
          <span>
            <strong>{clockOf(done * 1000)}</strong> of {clockOf(total * 1000)}
          </span>
        </div>
      </div>
      <div
        className="run-bar"
        role="progressbar"
        aria-label="Work that is done"
        aria-valuemin={0}
        aria-valuemax={Math.round(total)}
        aria-valuenow={Math.round(done)}
      >
        <i
          // Another request begins at its own place, it does not slide back.
          key={request}
          style={{ width: `${total ? (done / total) * 100 : 0}%` }}
        />
      </div>
      <div className="run-body">
        <ol
          className={"log" + (active ? " active" : "")}
          ref={list}
          tabIndex={0}
          aria-label="Log of this request"
        >
          {log.map((entry, i) => (
            <li key={i} className={entry.main ? "main" : undefined}>
              <time>{clockOf(entry.time - run.request.accepted)}</time>
              <b>{entry.who}</b>
              <span>{entry.text}</span>
            </li>
          ))}
        </ol>
        <Infrastructure run={run} at={at} />
      </div>
    </section>
  );
}
