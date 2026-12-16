/** ESPN football pages other than draft rooms: glue between the page, `chrome` and
 * the waiver helper's league reader (`espn-league.ts`). */
import { LeagueReader, type SnapshotMessage } from "./espn-league";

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
}
