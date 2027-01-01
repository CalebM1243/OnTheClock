import { useEffect, useState } from "preact/hooks";

/** Counts up each time the person comes back to the page (a tab shown again, the Back button)
 * or another tab saves something, so that what this browser keeps is read again (#1477). */
export function useComeBack(): number {
  const [times, setTimes] = useState(0);
  useEffect(() => {
    const again = (): void => setTimes((n) => n + 1);
    const shown = (): void => {
      if (document.visibilityState === "visible") again();
    };
    document.addEventListener("visibilitychange", shown);
    window.addEventListener("pageshow", again);
    window.addEventListener("storage", again);
    return () => {
      document.removeEventListener("visibilitychange", shown);
      window.removeEventListener("pageshow", again);
      window.removeEventListener("storage", again);
    };
  }, []);
  return times;
}
