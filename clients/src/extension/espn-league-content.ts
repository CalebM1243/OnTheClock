/** ESPN football pages other than draft rooms: glue between the page, `chrome`, the
 * waiver helper's league reader (`espn-league.ts`) and the "Share past drafts" button
 * (`espn-share-panel.ts`). */
import { LeagueReader, READ_TIMEOUT_MS, type SnapshotMessage } from "./espn-league";
import type { ShareAnswer, ShareRequest } from "./espn-share";
import { SharePanel } from "./espn-share-panel";

/** One ESPN read with the page's login; null when it fails or takes too long. */
async function read(url: string, headers: Record<string, string>): Promise<unknown> {
  try {
    const reply = await fetch(url, {
      credentials: "include",
      headers,
      signal: AbortSignal.timeout(READ_TIMEOUT_MS),
    });
    return reply.ok ? await reply.json() : null;
  } catch {
    return null;
  }
}

if (window.top === window) {
  new LeagueReader({
    href: () => location.href,
    cookies: () => document.cookie,
    fetch: (url, init) => fetch(url, init),
    send: (message: SnapshotMessage) =>
      chrome.runtime.sendMessage<SnapshotMessage, string>(message),
    setTimeout: (callback, ms) => setTimeout(callback, ms),
    clearTimeout: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
    setInterval: (callback, ms) => setInterval(callback, ms),
    now: () => Date.now(),
    history: true,
    log: (text) => console.info(`OnTheClock ${text}`),
  }).start();
  new SharePanel({
    document,
    href: () => location.href,
    cookies: () => document.cookie,
    read,
    send: (request: ShareRequest) => chrome.runtime.sendMessage<ShareRequest, ShareAnswer>(request),
    setInterval: (callback, ms) => setInterval(callback, ms),
  }).start();
}
