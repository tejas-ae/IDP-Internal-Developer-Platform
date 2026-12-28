import { createRoot } from "react-dom/client";
import "@fontsource-variable/archivo/wght.css";
import "@fontsource/ibm-plex-mono/latin-400.css";
import "@fontsource/ibm-plex-mono/latin-500.css";
import "@fontsource/ibm-plex-mono/latin-600.css";
import "../src/style.css";
import "../src/marks.css";
import "../src/home/home.css";
import { Frame } from "../src/home/drawing";
import { SHEET } from "../src/plan/axo";
import { Layers } from "../src/plan/Layers";
import { Picture, Plan } from "../src/plan/Plan";
import { scenes } from "../src/plan/scenes";

/**
 * Every drawing below the other, to look at them. With ?scene=platform&step=3 there is only this one moment, as
 * large as the page, which is how the pictures in docs/images are made. ?turn=0 shows the plan from above.
 * ?begin=60000 shows the pile of floors alone, one minute after its start.
 */
const query = new URLSearchParams(location.search);
const one = query.get("scene") as keyof typeof scenes | null;
const begin = query.get("begin");
document.documentElement.dataset.theme = query.get("theme") ?? "light";
createRoot(document.getElementById("root")!).render(
  one ? (
    <div className="home">
      <div className="plan ready drawn">
        <div className="blueprint">
          <svg className="drawing" viewBox={`0 0 ${SHEET.w} ${SHEET.h}`}>
            <Frame
              no={scenes[one].no}
              title={scenes[one].title}
              {...SHEET}
              tip="plan-tip"
            >
              <Picture
                scene={scenes[one]}
                turn={Number(query.get("turn") ?? 1)}
                step={Number(query.get("step") ?? 1)}
                refusal={query.get("refusal")}
              />
            </Frame>
          </svg>
        </div>
      </div>
    </div>
  ) : (
    <div className="home">
      <div className="wide" style={{ marginBlock: 40 }}>
        <Layers begin={begin ? Number(begin) : undefined} />
      </div>
      {!begin &&
        Object.entries(scenes).map(([name, scene]) => (
          <div key={name} className="wide" style={{ marginBlock: 40 }}>
            <Plan scene={scene} />
          </div>
        ))}
    </div>
  ),
);
