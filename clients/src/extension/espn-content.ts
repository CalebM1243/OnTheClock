/** The ESPN draft page's content script: glue between the page, `chrome`, the
 * capture (`EspnCapture`) and the panel (`Overlay`). */
import { useCardFonts } from "./card-font";
import { parsePanelTheme, THEME_STORAGE_KEY } from "./settings";
import {
  AGREE_FIRST,
  AGREE_LABEL,
  askAgreed,
  askConsent,
  CONSENT_MESSAGE,
  whenAgreed,
  type ConsentRequest,
  UPDATED_TEXT,
} from "./consent";
import { draftRoomFromUrl } from "../core/espn";
import { EspnCapture, type CapturePortLike } from "./espn-capture";
import { ESPN_PORT_NAME } from "./espn-relay";
import { espnPictures } from "./espn-pictures";
import { ESPN_DOCK } from "./dock";
import { Overlay, type WorkerPort } from "./overlay";
import { PORT_NAME } from "./protocol";

function port(name: string): WorkerPort & CapturePortLike {
  const opened = chrome.runtime.connect({ name });
  return {
    postMessage: (message: unknown) => opened.postMessage(message),
    disconnect: () => opened.disconnect(),
    onMessage: (listener) => opened.onMessage.addListener(listener),
    onDisconnect: (listener) => opened.onDisconnect.addListener(listener),
  };
}

const NOTICE_ID = "ontheclock-espn-notice";
const NOTICE_CSS =
  "all: initial; color-scheme: light dark; position: fixed; right: 16px; bottom: 16px; z-index: 2147483000; max-width: 320px; padding: 10px 12px; border-radius: 10px; background: light-dark(#fffdf9, #261b17); color: light-dark(#2a1911, #f8f1e6); border: 1px solid light-dark(#e8dac5, #443229); font: 13px/1.4 system-ui, sans-serif; display: block;";

const BUTTON_CSS = "all: revert; display: block; margin-top: 8px; font: inherit; cursor: pointer;";

/** A small notice for a problem before the panel exists (no league, no server, not
 * agreed to yet), with a button when there is something to open. */
function showNotice(text: string | null, button?: { label: string; run: () => void }): void {
  let host = document.getElementById(NOTICE_ID);
  if (text === null) {
    host?.remove();
    return;
  }
  if (host === null) {
    host = document.createElement("div");
    host.id = NOTICE_ID;
    host.style.cssText = NOTICE_CSS;
    document.documentElement.append(host);
  }
  host.textContent = `Handcuff: ${text}`;
  if (button === undefined) return;
  const made = document.createElement("button");
  made.type = "button";
  made.textContent = button.label;
  made.style.cssText = BUTTON_CSS;
  // The notice is in ESPN's page: only the person's own click counts.
  made.addEventListener("click", (event) => {
    if (event.isTrusted) button.run();
  });
  host.append(made);
}

if (window.top === window) {
  const loadFont = useCardFonts();
  const timers = {
    setTimeout: (callback: () => void, ms: number) => setTimeout(callback, ms),
    clearTimeout: (handle: unknown) => clearTimeout(handle as ReturnType<typeof setTimeout>),
  };
  const send = (request: ConsentRequest) => chrome.runtime.sendMessage(request);
  const mayRead = () => askAgreed(send);
  const capture: EspnCapture = new EspnCapture({
    window,
    fetch: async (url, init) => {
      if (!(await mayRead())) throw new Error("not agreed to yet");
      return fetch(url, init);
    },
    hidden: () => document.hidden,
    connect: () => port(ESPN_PORT_NAME),
    ...timers,
    onChange: () => {
      const problem = capture.problem;
      showNotice(capture.feedId === null && problem !== null ? problem.detail : null);
      if (problem !== null) console.warn(`Handcuff: ${problem.detail}`);
    },
  });
  const start = (): void => {
    showNotice(null);
    capture.begin();
    const overlay = new Overlay({
      document,
      href: () => location.href,
      connect: () => port(PORT_NAME),
      onMount: () => void loadFont(),
      build: chrome.runtime.getManifest().version,
      reports: { base: chrome.runtime.getURL(""), site: "espn" },
      storage: chrome.storage.sync,
      setInterval: (callback, ms) => setInterval(callback, ms),
      clearInterval: (handle) => clearInterval(handle as ReturnType<typeof setInterval>),
      ...timers,
      draftId: () => capture.feedId,
      moved: (feedId, slot) => capture.adopt(feedId, slot),
      notice: () => capture.notice,
      room: () => {
        const room = draftRoomFromUrl(location.href);
        return room === null ? null : `${room.leagueId}/${room.season}/${room.teamId ?? ""}`;
      },
      defaultSlot: () => capture.slot,
      ownTeam: () => capture.room?.teamId?.toString() ?? null,
      pictures: espnPictures(() => capture.playerList),
      dock: ESPN_DOCK,
    });
    overlay.start();
    chrome.storage.onChanged.addListener((changes, area) => {
      const change = changes[THEME_STORAGE_KEY];
      if (area === "sync" && change !== undefined)
        overlay.setTheme(parsePanelTheme(change.newValue));
    });
  };
  if (capture.room !== null) {
    let said = false;
    void whenAgreed({
      ask: () => askConsent(send),
      start,
      waiting: (old) => {
        if (said) return;
        said = true;
        if (old) {
          showNotice(UPDATED_TEXT);
          return;
        }
        const open = () => void send({ kind: CONSENT_MESSAGE, action: "open" });
        showNotice(AGREE_FIRST, { label: AGREE_LABEL, run: open });
      },
      setTimeout: timers.setTimeout,
    });
  }
}
