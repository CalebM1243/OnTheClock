/**
 * Keeps a phone's screen on while a draft is followed. A phone that dims and locks
 * between picks drops its connection, and the board is stale when the person looks
 * to pick. The browser releases the lock whenever the page is hidden, so it is asked
 * for again each time the page is shown. A browser without Wake Lock, or one that
 * refuses (low battery), simply goes on as before.
 */

interface Sentinel {
  release(): Promise<void>;
  addEventListener(type: "release", listener: () => void): void;
}
interface WakeLockApi {
  request(type: "screen"): Promise<Sentinel>;
}

/** Hold the screen awake until the returned function is called. */
export function keepScreenOn(
  nav: { readonly wakeLock?: WakeLockApi } = globalThis.navigator,
  doc: Pick<Document, "visibilityState" | "addEventListener" | "removeEventListener"> = document,
): () => void {
  const api = nav.wakeLock;
  if (api === undefined) return () => undefined;
  let sentinel: Sentinel | null = null;
  let stopped = false;
  let asking = false;
  const ask = (): void => {
    if (stopped || asking || sentinel !== null || doc.visibilityState !== "visible") return;
    asking = true;
    let pending: Promise<Sentinel>;
    try {
      pending = api.request("screen");
    } catch {
      // Some browsers (or a permissions policy) throw at once instead of refusing.
      asking = false;
      return;
    }
    pending.then(
      (made) => {
        asking = false;
        if (stopped) {
          void made.release().catch(() => undefined);
          return;
        }
        sentinel = made;
        made.addEventListener("release", () => {
          if (sentinel === made) sentinel = null;
        });
      },
      () => {
        asking = false;
      },
    );
  };
  doc.addEventListener("visibilitychange", ask);
  ask();
  return () => {
    stopped = true;
    doc.removeEventListener("visibilitychange", ask);
    const held = sentinel;
    sentinel = null;
    if (held !== null) void held.release().catch(() => undefined);
  };
}
