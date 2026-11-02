import { ExternalLink } from "lucide-react";
import { dateLabel } from "./domain";
import type { ArtifactView } from "./reportArtifacts";

export function OperationArtifacts({
  value,
  loading,
  error,
}: {
  value: ArtifactView | null;
  loading: boolean;
  error: string;
}) {
  return (
    <section
      className="operation-artifacts"
      aria-label="Recorded verification reports"
    >
      <h3>Recorded verification reports</h3>
      <p className="small muted">
        Reports for this whole operation. Their checks do not establish every
        selected step or current health.
      </p>
      {loading && <p role="status">Loading reviewed reports…</p>}
      {error && (
        <p role="alert">
          Reviewed reports could not be loaded. Catalog references remain
          available.
        </p>
      )}
      {!loading && !error && value?.coverage !== "reviewed_reports" && (
        <p>No reviewed operation reports are available in this view.</p>
      )}
      {value?.coverage === "reviewed_reports" && (
        <>
          <small className="block muted">
            Read {dateLabel(value.observed_at)} · Historical report summaries
          </small>
          {value.records.map((r) => (
            <details className="artifact-report" key={r.id}>
              <summary>
                <strong>{r.title}</strong>
                <span
                  className={
                    "badge " +
                    (r.status === "checkpoint_stopped"
                      ? "failed"
                      : r.status === "verified"
                        ? "complete"
                        : "unknown")
                  }
                >
                  {r.status === "verified"
                    ? "Recorded pass"
                    : r.status === "checkpoint_stopped"
                      ? "Earlier stop"
                      : "Earlier readback"}
                </span>
              </summary>
              <p className="small">
                {r.association === "operation_identity"
                  ? "Service, operation, generation, run and recorded result match."
                  : r.association === "linked_digest"
                    ? "Linked by its file digest from the original create verification."
                    : "Linked through the failed checkpoint digest and matching service; per-check sampling times were not independently recorded."}
              </p>
              <p className="small">
                Checks: {r.checks.recorded}/{r.checks.expected} recorded ·{" "}
                {r.checks.passed} passed · {r.checks.failed} failed ·{" "}
                {r.checks.missing} unrecorded.
              </p>
              <dl className="artifact-fields">
                {r.started_at && (
                  <>
                    <dt>Report started</dt>
                    <dd>{dateLabel(r.started_at)}</dd>
                  </>
                )}
                <dt>
                  {r.status === "historical_readback"
                    ? "Report recorded"
                    : "Report finished"}
                </dt>
                <dd>{dateLabel(r.recorded_at)}</dd>
                <dt>Executor source</dt>
                <dd>
                  <code>{r.source_commit}</code>
                </dd>
                <dt>Report SHA-256</dt>
                <dd>
                  <code>{r.sha256}</code>
                </dd>
              </dl>
              {r.metrics.map((m) => (
                <p className="small" key={m.key}>
                  Replacement launch → original workflow result:{" "}
                  {m.seconds.toFixed(3)}s. One recorded recovery interval; no
                  speedup or objective is established.
                </p>
              ))}
              <a
                className="link"
                href={r.href}
                target="_blank"
                rel="noreferrer"
              >
                Open original report <ExternalLink size={13} />
              </a>
            </details>
          ))}
          <p className="small muted">
            {value.layout !== "direct_success" &&
              "Earlier stops remain part of the record. "}
            An unrecorded check is not a passed check. Earlier absence does not
            prove current absence or completed deletion. Repository access is
            separate.
          </p>
        </>
      )}
    </section>
  );
}
