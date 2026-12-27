import { useEffect, useState } from "react";
import { api } from "./api";
import type { Spending } from "./spending";

/** What everything costs, asked for again as often as the list of services. In between, the page counts by itself. */
export function useSpending(active: boolean, client: typeof api = api) {
  const [value, setValue] = useState<Spending | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    setValue(null);
    setFailed(false);
    if (!active) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      if (!document.hidden)
        try {
          const found = await client.spending(controller.signal);
          if (controller.signal.aborted) return;
          setValue(found);
          setFailed(false);
        } catch {
          // The last prices are still right. Only a new or a deleted service would be missing.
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
  }, [active, client]);
  return { value, failed };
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
