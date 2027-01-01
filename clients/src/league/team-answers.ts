/** The answers the team view reads: each asked once and shared by every team opened on the
 * page; one that failed is asked again the next time. */
import { useEffect, useState } from "preact/hooks";

export interface Answer<T> {
  /** `null` while it is on its way. */
  readonly got: T | null;
  readonly again: () => void;
}

export function useAnswer<T extends { readonly kind: string }>(
  kept: Map<string, Promise<unknown>>,
  key: string,
  load: () => Promise<T>,
): Answer<T> {
  const [got, setGot] = useState<T | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setGot(null);
    let asked = kept.get(key) as Promise<T> | undefined;
    if (asked === undefined) {
      asked = load();
      kept.set(key, asked);
    }
    void asked.then((answer) => {
      if (answer.kind !== "ok" && kept.get(key) === asked) kept.delete(key);
      if (live) setGot(answer);
    });
    return () => {
      live = false;
    };
  }, [key, attempt]);
  return { got, again: () => setAttempt((n) => n + 1) };
}
