/**
 * Runs in the Sleeper page itself, before Sleeper's scripts, and listens to the
 * page's own sockets for news of a pick. It only listens: it never sends on a socket,
 * never opens one, and passes nothing of what it hears on. When a message names the
 * draft the page shows and mentions a pick, it posts a bare hint (the draft's id) to
 * the extension's content script, which asks the server to read the picks now
 * instead of at its next poll. The picks themselves still come from Sleeper's API.
 *
 * Why so early, and in the page: Sleeper's code may keep a reference to `WebSocket`
 * when it loads; installed first, that reference is ours. Sleeper is a single-page
 * app, so this runs on every Sleeper page and looks at the address each time.
 */
import { draftIdFromUrl, mentionsPick, SLEEPER_PICK_SEEN } from "../core/sleeper";

/** Hints closer together than this are one hint: a pick can arrive in a few messages. */
export const HINT_GAP_MS = 250;

interface TapWindow {
  WebSocket: typeof WebSocket;
  location: { href: string; origin: string };
  postMessage(message: unknown, origin: string): void;
  __ontheclockSleeperTap?: boolean;
}

export function installSleeperTap(win: TapWindow, now: () => number = () => Date.now()): boolean {
  if (win.__ontheclockSleeperTap === true) return false;
  win.__ontheclockSleeperTap = true;
  let lastAt = -Infinity;
  let lastDraft: string | null = null;

  const heard = (data: unknown): void => {
    const draftId = draftIdFromUrl(win.location.href);
    if (draftId === null || !mentionsPick(data, draftId)) return;
    const at = now();
    if (draftId === lastDraft && at - lastAt < HINT_GAP_MS) return;
    lastAt = at;
    lastDraft = draftId;
    win.postMessage({ kind: SLEEPER_PICK_SEEN, draftId }, win.location.origin);
  };

  const Original = win.WebSocket;
  if (typeof Original === "function") {
    // A Proxy, not a subclass: `instanceof WebSocket`, the constants and the
    // prototype all stay exactly as Sleeper expects.
    win.WebSocket = new Proxy(Original, {
      construct(target, args: unknown[], newTarget) {
        const socket = Reflect.construct(target, args, newTarget) as WebSocket;
        try {
          socket.addEventListener("message", (event: MessageEvent) => {
            try {
              heard(event.data);
            } catch {
              // Never let our listener break Sleeper's socket.
            }
          });
        } catch {
          // As above.
        }
        return socket;
      },
    });
  }
  return true;
}
