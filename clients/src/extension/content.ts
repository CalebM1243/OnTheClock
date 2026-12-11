/** The content script: glue between the page, `chrome` and `Overlay`. */
import { readPickSeen } from "../core/sleeper";
import { Overlay, type WorkerPort } from "./overlay";
import { PORT_NAME } from "./protocol";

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
  const overlay = new Overlay({
    document,
    href: () => location.href,
    connect,
    // Not `local`: that holds the token and is closed to content scripts.
    storage: chrome.storage.sync,
    setInterval: (callback, ms) => setInterval(callback, ms),
    clearInterval: (handle) => clearInterval(handle as ReturnType<typeof setInterval>),
    setTimeout: (callback, ms) => setTimeout(callback, ms),
    clearTimeout: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
  });
  overlay.start();
  // Hints from the tap in the page (`sleeper-tap.ts`). Anything in the page can post
  // one; all it can do is ask the server for an early read, which the server paces.
  window.addEventListener("message", (event: MessageEvent) => {
    if (event.source !== window) return;
    const draftId = readPickSeen(event.data);
    if (draftId !== null) overlay.pickSeen(draftId);
  });
}
