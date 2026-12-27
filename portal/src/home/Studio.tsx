import { Pause, Play } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Frame } from "./drawing";
import { Swap } from "../ui";
import { sheets } from "./sheets";

const PAUSE = 4600;
const still = () =>
  typeof matchMedia === "function" &&
  matchMedia("(prefers-reduced-motion: reduce)").matches;

/** The drawings, one sheet at a time. They explain themselves step by step until somebody takes over. */
export function Studio() {
  const [sheet, setSheet] = useState(0);
  const [step, setStep] = useState(1);
  const [playing, setPlaying] = useState(() => !still());
  const [visible, setVisible] = useState(true);
  const window_ = useRef<HTMLDivElement>(null);
  const { no, tab, title, summary, steps, draw } = sheets[sheet];

  useEffect(() => {
    if (!window_.current || typeof IntersectionObserver !== "function") return;
    const observer = new IntersectionObserver(([entry]) =>
      setVisible(entry.isIntersecting),
    );
    observer.observe(window_.current);
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    if (!playing || !visible) return;
    const next = setTimeout(() => {
      if (step < steps.length) setStep(step + 1);
      else {
        setSheet((sheet + 1) % sheets.length);
        setStep(1);
      }
    }, PAUSE);
    return () => clearTimeout(next);
  }, [playing, visible, sheet, step, steps.length]);

  const open = (index: number) => {
    setSheet((index + sheets.length) % sheets.length);
    setStep(1);
  };
  return (
    <div
      className={"studio" + (playing ? " playing" : "")}
      ref={window_}
      id="drawings"
    >
      <div className="studio-bar">
        <div
          role="tablist"
          aria-label="Drawings"
          onKeyDown={(event) => {
            const by = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
            if (!by) return;
            event.preventDefault();
            open(sheet + by);
            const all = event.currentTarget.querySelectorAll("button");
            all[(sheet + by + all.length) % all.length].focus();
          }}
        >
          {sheets.map((one, index) => (
            <button
              key={one.no}
              role="tab"
              id={"tab-" + one.no}
              aria-selected={index === sheet}
              aria-controls="drawing"
              tabIndex={index === sheet ? 0 : -1}
              onClick={() => open(index)}
            >
              <b>{one.no}</b>
              {one.tab}
              {index === sheet && (
                <i
                  aria-hidden="true"
                  style={{ width: `${(step / steps.length) * 100}%` }}
                />
              )}
            </button>
          ))}
        </div>
        <button className="play" onClick={() => setPlaying(!playing)}>
          {playing ? <Pause size={13} /> : <Play size={13} />}
          {playing ? "Pause" : "Play"}
        </button>
      </div>
      <div
        className="studio-body"
        role="tabpanel"
        id="drawing"
        aria-labelledby={"tab-" + no}
      >
        <div
          className="paper"
          tabIndex={0}
          role="group"
          aria-label={tab + ", drawing"}
        >
          <Swap id={no}>
            <svg
              className="drawing"
              viewBox="0 0 960 600"
              role="img"
              aria-label={summary}
            >
              <Frame no={no} title={title}>
                {draw(step)}
              </Frame>
            </svg>
          </Swap>
        </div>
        <Swap id={no}>
          <ol className="legend">
            {steps.map((one, index) => (
              <li
                key={one.title}
                className={index + 1 === step ? "current" : ""}
              >
                <button
                  aria-current={index + 1 === step ? "step" : undefined}
                  onClick={() => {
                    setPlaying(false);
                    setStep(index + 1);
                  }}
                >
                  <b>{index + 1}</b>
                  {one.title}
                </button>
                <p>{one.text}</p>
              </li>
            ))}
          </ol>
        </Swap>
      </div>
    </div>
  );
}
