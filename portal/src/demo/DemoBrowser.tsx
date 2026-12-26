import { useEffect, useState } from "react";
import { Globe } from "lucide-react";
import { isOwnApp } from "../templates";
import { Modal } from "../ui";
import { pageAt } from "./run";
import { demo } from "./store";
import type { Demo } from "./store";
import type { DemoService } from "./world";
import { addressOf } from "./script";

const SHOWN = 48;

/** What somebody would see at the address of the service. It asks again and again, as a user would. */
export function DemoBrowser({
  played,
  service,
  onClose,
}: {
  played: Demo;
  service: DemoService;
  onClose: () => void;
}) {
  const page = pageAt(played.runs, service, played.now);
  const version = page?.version;
  const [answers, setAnswers] = useState<
    { version?: string; tone: "odd" | "even" | "none" }[]
  >([]);
  const [asked, setAsked] = useState(0);
  const [answered, setAnswered] = useState(0);
  const online = !!page;
  useEffect(() => {
    if (online) demo.opened();
  }, [online]);
  useEffect(() => {
    setAsked((n) => n + 1);
    if (version) setAnswered((n) => n + 1);
    // Another version gets the other color.
    setAnswers((all) => {
      const last = all.at(-1);
      const tone = !version
        ? "none"
        : last?.version === version
          ? last.tone
          : last?.tone === "odd"
            ? "even"
            : "odd";
      return [...all, { version, tone } as const].slice(-SHOWN);
    });
    // The clock of the demo moves twice a second, and so does everybody who asks.
  }, [played.now]);
  return (
    <Modal title={`Open ${service.name}`} onClose={onClose}>
      <div className="browser">
        <div className="browser-bar">
          <Globe size={15} aria-hidden="true" />
          <code>{addressOf(service)}</code>
          <span className={"badge " + (page ? "complete" : "failed")}>
            {page ? "200" : "No answer"}
          </span>
        </div>
        <div className="browser-page">
          {!page ? (
            <p>Nobody answers at this address.</p>
          ) : page.body ? (
            <pre tabIndex={0}>{page.body}</pre>
          ) : (
            <p>
              <strong>Your app would answer here.</strong> The demo does not
              open or run the code of{" "}
              <code>{`${service.settings.repository}`}</code>.
            </p>
          )}
        </div>
      </div>
      <div className="answers">
        <span aria-hidden="true">
          {answers.map(({ tone }, i) => (
            <i key={asked - answers.length + i} className={tone} />
          ))}
        </span>
        <p>
          {page
            ? `Asked ${asked} times, answered ${answered} times. This is version ${version}.`
            : "Before a service is online, and after it is deleted, nobody is there."}
        </p>
      </div>
      <p className="fine">
        The demo draws this page. The address belongs to nobody
        {isOwnApp(service.template)
          ? "."
          : ", but the answer has the form of the real one."}
      </p>
    </Modal>
  );
}
