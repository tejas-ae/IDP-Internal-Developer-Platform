import { useEffect, useRef, useState } from "react";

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
