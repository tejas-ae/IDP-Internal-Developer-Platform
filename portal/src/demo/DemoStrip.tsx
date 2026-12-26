import { RotateCcw } from "lucide-react";
import "./demo.css";
import { loginPath } from "../entry";
import { demo } from "./store";
import { speeds } from "./world";
import type { Speed } from "./world";

export function Speeds({ speed }: { speed: Speed }) {
  return (
    <div className="speeds" role="group" aria-label="Speed of the demo">
      {speeds.map((one) => (
        <button
          key={one}
          aria-pressed={speed === one}
          aria-label={one === 1 ? "Real time, 1×" : undefined}
          title={one === 1 ? "As long as on AWS" : `${one} times as fast`}
          onClick={() => demo.speed(one)}
        >
          {one === 1 && <span className="roomy">Real time</span>}
          <span className={one === 1 ? "tight" : undefined}>{one}×</span>
        </button>
      ))}
    </div>
  );
}

/** Always in sight, so nobody takes the demo for the real thing or the other way round. */
export function DemoStrip({
  speed,
  signedIn,
  onStartOver,
}: {
  speed: Speed;
  signedIn: boolean;
  onStartOver: () => void;
}) {
  return (
    <aside className="demo-strip" aria-label="Demo">
      <div>
        <strong>Demo</strong>
        <p>
          You are the developer and the operator.{" "}
          <span>Nothing is created on AWS.</span>
        </p>
        <Speeds speed={speed} />
        <button
          className="start-over"
          aria-label="Start over"
          title="Start over"
          onClick={onStartOver}
        >
          <RotateCcw size={15} />
          <span>Start over</span>
        </button>
        {!signedIn && <a href={loginPath}>Sign in</a>}
      </div>
    </aside>
  );
}
