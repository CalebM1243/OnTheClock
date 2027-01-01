/** ESPN football pages other than draft rooms: glue between the page, `chrome`, the
 * waiver helper's league reader (`espn-league.ts`) and the "Share past drafts" button
 * (`espn-share-panel.ts`). */
import { leaguePageFromUrl } from "../core/espn-waivers";
import { askAgreed, askConsent, whenAgreed } from "./consent";
import { LeagueReader, READ_TIMEOUT_MS, type SnapshotMessage } from "./espn-league";
import type { ShareAnswer, ShareRequest } from "./espn-share";
import {
  LEAGUE_PORT_NAME,
  LeagueNotes,
  retryable,
  SignInWatch,
  type NoteAnswer,
  type NoteRequest,
  type WatchPort,
} from "./espn-league-note";
import { SharePanel } from "./espn-share-panel";

/** The port to the worker, as `SignInWatch` uses it; null if the extension was reloaded
 * under this page. */
function connectWorker(): WatchPort | null {
  try {
    const port = chrome.runtime.connect({ name: LEAGUE_PORT_NAME });
    return {
      onMessage: (callback) => port.onMessage.addListener(callback),
      onDisconnect: (callback) =>
        port.onDisconnect.addListener(() => {
          void chrome.runtime.lastError;
          callback();
        }),
      disconnect: () => port.disconnect(),
    };
  } catch {
    return null;
  }
}

/** Whether the person has agreed (asked before every read, so withdrawing stops them). */
const mayRead = (): Promise<boolean> => askAgreed((request) => chrome.runtime.sendMessage(request));

/** One ESPN read with the page's login; null when it fails or takes too long. */
async function read(url: string, headers: Record<string, string>): Promise<unknown> {
  try {
    if (!(await mayRead())) return null;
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
    fetch: async (url, init) => {
      if (!(await mayRead())) throw new Error("not agreed to yet");
      return fetch(url, init);
    },
    send: (message: SnapshotMessage) =>
      chrome.runtime.sendMessage<SnapshotMessage, string>(message),
    setTimeout: (callback, ms) => setTimeout(callback, ms),
    clearTimeout: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
    setInterval: (callback, ms) => setInterval(callback, ms),
    now: () => Date.now(),
    history: true,
    log: (text) => console.info(`Handcuff ${text}`),
    onNote: (note, page, drafted) => {
      void notes.reported(page.leagueId, page.season, note, drafted);
      // Hold the port only while a sign-in or the server is what stops the read.
      waiting = retryable(note);
      if (waiting) watch.open();
      else watch.close();
    },
  });
  let waiting = false;
  const watch = new SignInWatch({ connect: connectWorker, onSignedIn: () => reader.signedIn() });
  watch.open(); // learns the worker's sign-in count, then lets go once the first read is fine
  setInterval(() => {
    if (waiting) watch.open(); // the worker may have stopped: ask for the count again
  }, 20_000);
  // The panel first, so a note has somewhere to go when the first read ends.
  panel.start();
  // Nothing is read before the person has agreed: the note says what is left to do.
  let told: string | null = null;
  const report = (kind: "agree" | "updated" | null): void => {
    const page = leaguePageFromUrl(location.href);
    if (page === null || (kind !== null && told === page.leagueId)) return;
    told = kind === null ? null : page.leagueId;
    void notes.reported(page.leagueId, page.season, kind);
  };
  void whenAgreed({
    ask: () => askConsent((request) => chrome.runtime.sendMessage(request)),
    start: () => {
      if (told !== null) report(null);
      reader.start();
    },
    waiting: (old) => report(old ? "updated" : "agree"),
    setTimeout: (callback, ms) => setTimeout(callback, ms),
  });
}
