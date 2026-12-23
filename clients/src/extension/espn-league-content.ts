/** ESPN football pages other than draft rooms: glue between the page, `chrome`, the
 * waiver helper's league reader (`espn-league.ts`) and the "Share past drafts" button
 * (`espn-share-panel.ts`). */
import { LeagueReader, READ_TIMEOUT_MS, type SnapshotMessage } from "./espn-league";
import type { ShareAnswer, ShareRequest } from "./espn-share";
import {
  LEAGUE_PORT_NAME,
  LeagueNotes,
  SIGNED_IN,
  type NoteAnswer,
  type NoteRequest,
} from "./espn-league-note";
import { SharePanel } from "./espn-share-panel";

/** A link to the worker that stays open while the page does, so the worker can say the
 * person signed in. Opened again (at most once a check) if the worker went away. */
function keepPort(onSignedIn: () => void): () => void {
  let port: chrome.runtime.Port | null = null;
  return () => {
    if (port !== null) return;
    try {
      const opened = chrome.runtime.connect({ name: LEAGUE_PORT_NAME });
      opened.onMessage.addListener((message: unknown) => {
        if (message === SIGNED_IN) onSignedIn();
      });
      opened.onDisconnect.addListener(() => {
        void chrome.runtime.lastError;
        port = null;
      });
      port = opened;
    } catch {
      port = null; // the extension was reloaded under this page
    }
  };
}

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
  const panel = new SharePanel({
    document,
    href: () => location.href,
    cookies: () => document.cookie,
    read,
    send: (request: ShareRequest) => chrome.runtime.sendMessage<ShareRequest, ShareAnswer>(request),
    setInterval: (callback, ms) => setInterval(callback, ms),
  });
  const notes = new LeagueNotes({
    panel: { setNote: (view, handlers) => panel.setNote(view, handlers) },
    ask: (request) => chrome.runtime.sendMessage<NoteRequest, NoteAnswer>(request),
  });
  const reader = new LeagueReader({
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
    onNote: (note, page) => void notes.reported(page.leagueId, page.season, note),
  });
  const connect = keepPort(() => reader.signedIn());
  connect();
  setInterval(connect, 5_000);
  // The panel first, so a note has somewhere to go when the first read ends.
  panel.start();
  reader.start();
}
