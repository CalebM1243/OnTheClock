/** The content script: glue between the page, `chrome` and `Overlay`. */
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
  new Overlay({
    document,
    href: () => location.href,
    connect,
    storage: chrome.storage.local,
    setInterval: (callback, ms) => setInterval(callback, ms),
    clearInterval: (handle) => clearInterval(handle as ReturnType<typeof setInterval>),
    setTimeout: (callback, ms) => setTimeout(callback, ms),
    clearTimeout: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
  }).start();
}
