import { useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";

/** Some people get dizzy from movement and tell their system so. Then everything stands still. */
export const still = () =>
  typeof matchMedia !== "function" ||
  matchMedia("(prefers-reduced-motion: reduce)").matches;

/** True from the moment something was on the screen for the first time. */
export function useSeen<T extends Element>(share = 0.2) {
  const ref = useRef<T>(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    if (!ref.current || seen) return;
    if (typeof IntersectionObserver !== "function" || still()) {
      setSeen(true);
      return;
    }
    const observer = new IntersectionObserver(
      ([entry]) => entry.isIntersecting && setSeen(true),
      { threshold: share },
    );
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [seen, share]);
  return [ref, seen] as const;
}

/** Whether something is on the screen right now, and whether it ever was. What nobody sees can rest. */
export function useOnScreen<T extends Element>(share = 0) {
  const ref = useRef<T>(null);
  const [visible, setVisible] = useState(false);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    if (!ref.current || typeof IntersectionObserver !== "function") {
      setVisible(true);
      setSeen(true);
      return;
    }
    const observer = new IntersectionObserver(
      ([entry]) => {
        setVisible(entry.isIntersecting);
        if (entry.intersectionRatio >= share) setSeen(true);
      },
      { threshold: [0, share] },
    );
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [share]);
  return [ref, visible, seen] as const;
}

/**
 * Let the whole page glide from one state to the next. style.css says how for each occasion: another page of
 * the portal, another door of the site, or another theme. A browser that cannot do this just shows the next
 * state. `after` finds the new page in place.
 */
export function smoothly(
  occasion: "page" | "door" | "theme",
  change: () => void,
  after?: () => void,
) {
  const show = () => {
    flushSync(change);
    // A new page begins at its top.
    if (occasion !== "theme") window.scrollTo({ top: 0, behavior: "instant" });
    after?.();
  };
  if (still() || typeof document.startViewTransition !== "function") {
    show();
    return;
  }
  const root = document.documentElement;
  root.dataset.moving = occasion;
  const mine = document.startViewTransition(show);
  latest = mine;
  void mine.finished
    .catch(() => {})
    .then(() => {
      // Somebody may have clicked again in the meantime. Then the next one is still on its way.
      if (latest === mine) delete root.dataset.moving;
    });
}
let latest: ViewTransition | undefined;
