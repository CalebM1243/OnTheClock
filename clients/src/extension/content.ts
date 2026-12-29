/** The content script: glue between the page, `chrome` and `Overlay`. */
import { readBlockMessage, readSleeperDraft } from "../core/auction-block";
import { readDraftChanged, readPickSeen } from "../core/sleeper";
import { askAgreed } from "./consent";
import { useCardFonts } from "./card-font";
import { Overlay, type WorkerPort } from "./overlay";
import { PORT_NAME } from "./protocol";
import { parsePanelTheme, THEME_STORAGE_KEY } from "./settings";

function connect(): WorkerPort {
  const port = chrome.runtime.connect({ name: PORT_NAME });
  return {
    postMessage: (message) => port.postMessage(message),
    disconnect: () => port.disconnect(),
    onMessage: (listener) => port.onMessage.addListener(listener),
    onDisconnect: (listener) => port.onDisconnect.addListener(listener),
  };
}

// Only in the top page, never in a frame inside it.
if (window.top === window) {
  const loadFont = useCardFonts();
  const overlay = new Overlay({
    document,
    href: () => location.href,
    connect,
    onMount: () => void loadFont(),
    build: chrome.runtime.getManifest().version,
    reports: { base: chrome.runtime.getURL(""), site: "sleeper" },
    // Not `local`: that holds the token and is closed to content scripts.
    storage: chrome.storage.sync,
    setInterval: (callback, ms) => setInterval(callback, ms),
    clearInterval: (handle) => clearInterval(handle as ReturnType<typeof setInterval>),
    setTimeout: (callback, ms) => setTimeout(callback, ms),
    clearTimeout: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
    // Sleeper's public API, as the page itself could read it: no cookies sent.
    readDraft: async (draftId) => {
      const yes = await askAgreed((request) => chrome.runtime.sendMessage(request));
      return yes ? readSleeperDraft((url, init) => fetch(url, init), draftId) : null;
    },
  });
  overlay.start();
  // The panel's colours, changed in the settings page, apply to a panel already open.
  chrome.storage.onChanged.addListener((changes, area) => {
    const change = changes[THEME_STORAGE_KEY];
    if (area === "sync" && change !== undefined) overlay.setTheme(parsePanelTheme(change.newValue));
  });
  // News from the tap in the page (`sleeper-tap.ts`). Anything in the page can post
  // it. A pick hint can only ask the server for an early read, which the server
  // paces; the block is checked field by field and only ever shown as text. (The
  // overlay itself listens for the network coming back.)
  window.addEventListener("message", (event: MessageEvent) => {
    if (event.source !== window) return;
    const draftId = readPickSeen(event.data);
    if (draftId !== null) overlay.pickSeen(draftId);
    const changed = readDraftChanged(event.data);
    if (changed !== null) overlay.draftSeen(changed);
    const block = readBlockMessage(event.data);
    if (block !== null) overlay.block(block.draftId, block.news);
  });
}
