import { dateLabel, operationStatus, versionName } from "./domain";
import type { Operation, Status } from "./domain";
import type { Waits } from "./starts";

/** Why a request waits, in the words of the program that takes them. Undefined if it has said nothing. */
export function because(waits: Waits | null | undefined): string | undefined {
  if (!waits) return undefined;
  if (!waits.watched)
    return `Nobody is looking for requests right now. The last look was on ${dateLabel(waits.looked_at)}.`;
  return (
    waits.because ??
    (waits.by_itself
      ? "It starts by itself."
      : "Somebody who runs the platform has to start it.")
  );
}
/** Why it waits, or else what is given here, and since when. */
const waiting = (operation: Operation, otherwise: string) =>
  `${because(operation.waits) ?? otherwise} It has been waiting since ${dateLabel(operation.accepted_at)}.`;
const NOBODY = "Nobody has started it yet.";
/** One plain sentence about a request. It repeats the record and adds nothing to it. */
export function requestSentence(
  operation: Operation | null,
  states: Status[],
  titles: string[],
  reason?: string,
  /** A web service goes in an order of its own. For everything else Terraform decides. */
  application = true,
) {
  if (!operation) return "No request is loaded for this service.";
  const label = operationStatus(operation).label;
  if (
    operation.kind === "delete" &&
    !operation.finished_at &&
    operation.delivery_error === "STILL_HOLDS_FILES"
  )
    return "The deletion waits, because the bucket still holds files. They stay. Empty it, with all earlier versions, and then the deletion can go on.";
  const active = states.indexOf("active"),
    failed = states.indexOf("failed");
  switch (label) {
    case "Completed":
      if (operation.trigger === "database")
        return operation.chosen_database
          ? `The app was connected to the database ${operation.chosen_database} on ${dateLabel(operation.finished_at)}. Its version stayed the same.`
          : `The app was disconnected from its database on ${dateLabel(operation.finished_at)}. Its data stays there.`;
      if (operation.version_of)
        return `Version ${versionName(operation)} is online again since ${dateLabel(operation.finished_at)}.${operation.trigger === "return" && reason ? ` What came after it was not healthy. ${reason}` : ""}`;
      return `This ${operation.kind} request finished on ${dateLabel(operation.finished_at)}.`;
    case "Deleted":
      return `This service was deleted on ${dateLabel(operation.finished_at)}. Its history stays here.`;
    case "Deleting":
      return application
        ? "This service is being deleted. Its writers are blocked first, then everything goes in a fixed order. This can take a quarter of an hour."
        : "This service is being deleted. Terraform removes exactly what belongs to it. Then AWS is asked whether anything is left.";
    case "Releasing":
      return `${operation.trigger === "push" ? "A push started this release. " : ""}The newest version is being built and put online. The version from before answers until it is ready.`;
    case "Changing its database":
      return "The running version is started once more with its new setting. The old one answers until it is ready.";
    case "Waiting to change its database":
      return `The change is saved. ${waiting(operation, NOBODY)}`;
    case "Going back":
      return operation.trigger === "return"
        ? `The last change was started and is not healthy.${reason ? ` ${reason}` : ""} The last good one is coming back.`
        : `Version ${versionName(operation)} is coming back. Nothing is built for it, so this takes about a minute.`;
    case "Taken back":
      if (operation.trigger === "database")
        return `The app was started ${operation.chosen_database ? `with the database ${operation.chosen_database}` : "without its database"} and was not healthy.${reason ? ` ${reason}` : ""} It went back to how it was before.`;
      return `This version was started and was not healthy.${reason ? ` ${reason}` : ""} The version from before came back.`;
    case "Waiting to go back":
    case "Waiting to be released":
      return `The release is saved. ${waiting(operation, NOBODY)}`;
    case "Waiting to be deleted":
      return `The deletion is saved. ${waiting(operation, NOBODY)}`;
    case "Failed":
      if (reason && operation.trigger === "database")
        return `The database of this app did not change. ${reason} The app keeps running as before.`;
      if (reason && operation.kind === "release")
        return `This release did not happen. ${reason} The version from before keeps running, and you can release again.`;
      return failed >= 0
        ? `This request stopped. “${titles[failed]}” needs attention.`
        : "This request stopped and needs attention.";
    case "Building":
      return "Your newest commit is being built and started once as a test. Nothing is created before it answers.";
    case "Build failed":
      return `${operation.requested_source_commit ? `Commit ${operation.requested_source_commit.slice(0, 7)}` : "The last commit"} was not accepted. ${operation.build_error} Push a correction, and it is built by itself.`;
    case "Cancelled":
      if (reason?.startsWith("Cancelled "))
        return "This request was cancelled before anything was created.";
      return reason
        ? `An operator did not approve this request: “${reason}”`
        : "This request was cancelled.";
    case "Awaiting operator":
      return `The request is saved. ${waiting(operation, "Somebody who runs the platform has to start the work.")}`;
    case "Needs reconciliation":
      return "The result of a step is unclear. An operator has to look at it first.";
    case "Running":
      return active >= 0
        ? `“${titles[active]}” is in progress.`
        : "The workflow is running. This view does not know the exact step.";
    case "Starting":
      return "The platform has taken this request and prepares its infrastructure. The rest follows by itself.";
    case "Accepted":
      return `The request is saved. ${waiting(operation, "Nobody has started the work yet.")}`;
    default:
      return "The catalog reports a state that this view does not know.";
  }
}
