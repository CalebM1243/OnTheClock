/** The background service worker: glue between `chrome` and `DraftRelay`. */
import { PORT_NAME } from "./protocol";
import { DraftRelay } from "./relay";
import { SERVER_KEYS, loadServerSettings } from "./settings";

const relay = new DraftRelay({
  loadSettings: () => loadServerSettings(chrome.storage.local),
  openSettings: () => void chrome.runtime.openOptionsPage(),
  log: (text) => console.warn(`OnTheClock: ${text}`),
});

chrome.runtime.onConnect.addListener((port) => {
  // Only this extension's own content scripts, running in a tab.
  if (port.name !== PORT_NAME || port.sender?.id !== chrome.runtime.id || !port.sender.tab) {
    port.disconnect();
    return;
  }
  relay.connected(port);
  port.onMessage.addListener((message: unknown) => relay.received(port, message));
  port.onDisconnect.addListener(() => relay.disconnected(port));
});

chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "local" && SERVER_KEYS.some((key) => key in changes)) relay.settingsChanged();
});

chrome.action.onClicked.addListener(() => void chrome.runtime.openOptionsPage());
