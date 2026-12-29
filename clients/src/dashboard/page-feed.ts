/**
 * The draft page reads a followed Sleeper draft itself and hands it to our server, as the
 * extension does (`core/sleeper-feed.ts`), so a phone without the extension costs the
 * server almost no Sleeper calls (#1461). Sleeper limits calls by address, and the
 * server's one address could follow only about seven such drafts.
 *
 * If Sleeper can't be read from here (blocked, offline), or the page sleeps, the feeding
 * stops and the server reads the draft itself, as before.
 */
import { SLEEPER_API } from "../core/auction-block";
import type { ChannelStatus } from "../core/channel";
import { DRAFT_ID } from "../core/ids";
import { SleeperFeeder, type FeedDeps, type FeedFetch } from "../core/sleeper-feed";

/** The longest the live channel waits for the first hand-over. */
export const PRIME_WAIT_MS = 4_000;

/** What the feeding needs of the browser. */
export type PageFeedDeps = Pick<FeedDeps, "fetch" | "setTimeout" | "clearTimeout" | "now">;

/** Says to our server that the feed is from the page, not the extension. */
export const FROM_PAGE = "by=page";

/** The browser's `fetch` for both sides: Sleeper gets no cookie and no page address; our
 * server gets the signed-in session, and is told the feed is the page's. */
export function browserFeed(
  fetchFn: (url: string, init: RequestInit) => ReturnType<FeedFetch>,
): PageFeedDeps {
  return {
    fetch: (url, init) =>
      url.startsWith(`${SLEEPER_API}/`)
        ? fetchFn(url, { ...init, credentials: "omit", referrerPolicy: "no-referrer" })
        : fetchFn(`${url}?${FROM_PAGE}`, {
            ...init,
            credentials: "same-origin",
            cache: "no-store",
          }),
    setTimeout: (callback, ms) => setTimeout(callback, ms),
    clearTimeout: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
    now: () => Date.now(),
  };
}

export interface PageFeed {
  /** Resolves when the first hand-over is done, or has taken too long. */
  readonly ready: Promise<void>;
  /** Keep in step with the live channel: no feeding once it has stopped. */
  follow(status: ChannelStatus): void;
  stop(): void;
}

/** Feeds `draftId` until `stop`; null when it is not a Sleeper draft (or there is nothing
 * to read with). */
export function pageFeed(
  deps: PageFeedDeps | undefined,
  draft: { readonly draftId: string; readonly baseUrl: string; readonly token: string },
): PageFeed | null {
  if (deps === undefined || !DRAFT_ID.test(draft.draftId)) return null;
  const feed: FeedDeps = { ...deps, baseUrl: draft.baseUrl, token: draft.token };
  const hidden = (): boolean => document.visibilityState !== "visible";
  const make = (): SleeperFeeder => new SleeperFeeder(feed, draft.draftId, undefined, { hidden });
  let feeder: SleeperFeeder | null = make();
  let channelStopped = false;
  // Primed first, so the server knows the draft is fed before the channel names it.
  const primed = feeder.prime();
  let late: unknown;
  const ready = Promise.race([
    primed,
    new Promise<void>((resolve) => {
      late = deps.setTimeout(resolve, PRIME_WAIT_MS);
    }),
  ]).then(() => {
    deps.clearTimeout(late);
    feeder?.start();
  });
  /** Back in sight or on the network: read now; a feeder that gave up is made again. */
  const back = (): void => {
    if (channelStopped || feeder === null || feeder.over || hidden()) return;
    if (!feeder.ended) {
      feeder.lookNow();
      return;
    }
    feeder = make();
    void feeder.prime();
    feeder.start();
  };
  const end = (): void => {
    feeder?.stop();
  };
  window.addEventListener("online", back);
  document.addEventListener("visibilitychange", back);
  return {
    ready,
    follow(status) {
      if (status.phase === "stopped") {
        channelStopped = true;
        end();
      } else if (status.phase === "connecting" && channelStopped) {
        channelStopped = false; // the person asked again
        back();
      }
    },
    stop() {
      window.removeEventListener("online", back);
      document.removeEventListener("visibilitychange", back);
      end();
      feeder = null;
    },
  };
}
