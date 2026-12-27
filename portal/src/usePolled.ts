import { useCallback, useEffect, useState } from "react";

/** Something that the API is asked for again and again, as often as for the list of services. */
export function usePolled<T>(
  active: boolean,
  ask: (signal: AbortSignal) => Promise<T>,
) {
  const [value, setValue] = useState<T | null>(null);
  const [failed, setFailed] = useState(false);
  const [round, setRound] = useState(0);
  useEffect(() => {
    if (!active) {
      setValue(null);
      setFailed(false);
      return;
    }
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      if (!document.hidden)
        try {
          const found = await ask(controller.signal);
          if (controller.signal.aborted) return;
          setValue(found);
          setFailed(false);
        } catch {
          // The last answer stays. It says itself from when it is.
          if (controller.signal.aborted) return;
          setFailed(true);
        }
      timer = setTimeout(load, 15_000);
    }
    void load();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [active, ask, round]);
  /** Ask now, because something has just changed. */
  const refresh = useCallback(() => setRound((x) => x + 1), []);
  return { value, failed, refresh };
}

/** The time, once a second, as long as there is something to count. */
export function useNow(active: boolean) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [active]);
  return now;
}
