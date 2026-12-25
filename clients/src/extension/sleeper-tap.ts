/**
 * Runs in the Sleeper page itself, before Sleeper's scripts, and listens to the
 * page's own sockets. It only listens: it never sends on a socket and never opens
 * one. It passes two things on to the extension's content script, and nothing else
 * of what it hears:
 *
 * - When a message names the draft the page shows and mentions a pick, a bare hint
 *   (the draft's id), so the content script asks the server to read the picks now
 *   instead of at its next poll. The picks themselves still come from Sleeper's API.
 * - When a new copy of the draft arrives that isn't for a pick, the same kind of bare
 *   hint, so the draft and its traded picks are read at once.
 * - In an auction, the player on the block (Sleeper's player id, the high bid, the
 *   board columns of the bidder and the nominator, and when bidding ends), read from
 *   the copy of the draft the socket sends with every change. No user ids or names.
 *
 * Why so early, and in the page: Sleeper's code may keep a reference to `WebSocket`
 * when it loads; installed first, that reference is ours. Sleeper is a single-page
 * app, so this runs on every Sleeper page and looks at the address each time.
 */
import { blockFromFrame, SLEEPER_BLOCK, type BlockMessage } from "../core/auction-block";
import {
  draftChanged,
  draftIdFromUrl,
  mentionsPick,
  SLEEPER_DRAFT_CHANGED,
  SLEEPER_PICK_SEEN,
} from "../core/sleeper";

/** Hints closer together than this are made one, sent when the gap is over: a pick can
 * arrive in a few messages. */
export const HINT_GAP_MS = 250;

interface TapWindow {
  WebSocket: typeof WebSocket;
  location: { href: string; origin: string };
  postMessage(message: unknown, origin: string): void;
  __ontheclockSleeperTap?: boolean;
}

export function installSleeperTap(
  win: TapWindow,
  now: () => number = () => Date.now(),
  later: (callback: () => void, ms: number) => unknown = (callback, ms) => setTimeout(callback, ms),
): boolean {
  if (win.__ontheclockSleeperTap === true) return false;
  win.__ontheclockSleeperTap = true;
  let lastAt = -Infinity;
  let lastDraft: string | null = null;
  /** A hint held back by the gap is waiting to be sent. */
  let held = false;

  const tell = (draftId: string): void => {
    lastAt = now();
    lastDraft = draftId;
    win.postMessage({ kind: SLEEPER_PICK_SEEN, draftId }, win.location.origin);
  };

  const heard = (data: unknown): void => {
    const draftId = draftIdFromUrl(win.location.href);
    if (draftId === null) return;
    const news = blockFromFrame(data, draftId);
    if (news !== null) {
      const message: BlockMessage = { kind: SLEEPER_BLOCK, draftId, news };
      win.postMessage(message, win.location.origin);
    }
    if (draftChanged(data, draftId)) {
      // The feeder paces the reads this asks for, so it needs no gap here.
      win.postMessage({ kind: SLEEPER_DRAFT_CHANGED, draftId }, win.location.origin);
      // Not a pick as well, though the draft it carries says "pick" (`pick_timer`): the
      // server's reads for that hint used up what it may spend on looking at the draft,
      // and a pause showed half a minute late. The feeder reads the picks too.
      return;
    }
    if (!mentionsPick(data, draftId)) return;
    const wait = draftId === lastDraft ? lastAt + HINT_GAP_MS - now() : 0;
    if (wait <= 0) {
      tell(draftId);
    } else if (!held) {
      // Not dropped: it may be the next pick (autopicks come back to back), and the
      // picks are otherwise not read again until the 10 s heartbeat.
      held = true;
      later(() => {
        held = false;
        try {
          tell(draftId);
        } catch {
          // The page is going away.
        }
      }, wait);
    }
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
