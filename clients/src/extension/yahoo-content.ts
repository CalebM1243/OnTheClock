/** The Yahoo draft page's content script: glue between the page, `chrome`, the capture
 * (`YahooCapture`) and the panel (`Overlay`). It is not part of the build or the
 * manifest until a recording of the football room fills in `YAHOO_ROOM`
 * (see `core/yahoo.ts`); until then `capture.room` is null and nothing runs. */
import { parsePanelTheme, THEME_STORAGE_KEY } from "./settings";
import { type CapturePortLike } from "./espn-capture";
import { YAHOO_DOCK } from "./dock";
import { Overlay, type WorkerPort } from "./overlay";
import { PORT_NAME } from "./protocol";
import { YahooCapture } from "./yahoo-capture";
import { YAHOO_PORT_NAME } from "./yahoo-platform";

function port(name: string): WorkerPort & CapturePortLike {
  const opened = chrome.runtime.connect({ name });
  return {
    postMessage: (message: unknown) => opened.postMessage(message),
    disconnect: () => opened.disconnect(),
    onMessage: (listener) => opened.onMessage.addListener(listener),
    onDisconnect: (listener) => opened.onDisconnect.addListener(listener),
  };
}

if (window.top === window) {
  const timers = {
    setTimeout: (callback: () => void, ms: number) => setTimeout(callback, ms),
    clearTimeout: (handle: unknown) => clearTimeout(handle as ReturnType<typeof setTimeout>),
  };
  const capture: YahooCapture = new YahooCapture({
    window,
    fetch: (url, init) => fetch(url, init),
    connect: () => port(YAHOO_PORT_NAME),
    ...timers,
    onChange: () => {
      if (capture.problem !== null) console.warn(`Handcuff: ${capture.problem.detail}`);
    },
  });
  if (capture.room !== null) {
    capture.begin();
    const overlay = new Overlay({
      document,
      href: () => location.href,
      connect: () => port(PORT_NAME),
      build: chrome.runtime.getManifest().version,
      storage: chrome.storage.sync,
      setInterval: (callback, ms) => setInterval(callback, ms),
      clearInterval: (handle) => clearInterval(handle as ReturnType<typeof setInterval>),
      ...timers,
      draftId: () => capture.feedId,
      moved: (feedId, slot) => capture.adopt(feedId, slot),
      notice: () => capture.problem?.detail ?? capture.notice,
      defaultSlot: () => capture.slot,
      ownTeam: () => capture.room?.teamId?.toString() ?? null,
      ...(YAHOO_DOCK === null ? {} : { dock: YAHOO_DOCK }),
    });
    overlay.start();
    chrome.storage.onChanged.addListener((changes, area) => {
      const change = changes[THEME_STORAGE_KEY];
      if (area === "sync" && change !== undefined)
        overlay.setTheme(parsePanelTheme(change.newValue));
    });
  }
}
