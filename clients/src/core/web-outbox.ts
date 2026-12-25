/** The `Outbox` of a page of the site: posts straight to the server it came from, with
 * the session cookie, or the key kept in this browser where that is how it signs in. */
import { loadRemembered, type TextStore } from "../dashboard/remembered";
import { fromForPath } from "../site/problem-path";
import type { Outbox } from "./reports";

export const DAY_KEY = "ontheclock.pageErrors.v1";
export const PER_DAY = 5;

/** At most `PER_DAY` reports a day from one browser. Without storage, the once a page
 * view limit is all there is. */
export function underDayLimit(storage: TextStore, day: string): boolean {
  let sent = 0;
  const [kept, count] = (storage.getItem(DAY_KEY) ?? "").split(" ");
  if (kept === day) sent = Number(count) || 0;
  if (sent >= PER_DAY) return false;
  try {
    storage.setItem(DAY_KEY, `${day} ${sent + 1}`);
  } catch {
    // Nowhere to count: send this one.
  }
  return true;
}

function post(path: string, body: unknown, token: string): void {
  void fetch(path, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(token === "" ? {} : { Authorization: `Bearer ${token}` }),
    },
    body: JSON.stringify(body),
    credentials: "same-origin",
    keepalive: true,
  }).catch(() => undefined);
}

/** A browser that blocks storage throws at the first touch of it. */
const NOWHERE: TextStore = { getItem: () => null, setItem: () => {} };

function browserKeeps(): TextStore {
  try {
    return localStorage;
  } catch {
    return NOWHERE;
  }
}

export function webOutbox(storage: TextStore = browserKeeps()): Outbox {
  const token = (): string => loadRemembered(storage).token;
  return {
    base: `${location.origin}/app/`,
    page: () => fromForPath(location.pathname),
    pageError: (report) => {
      if (underDayLimit(storage, new Date().toDateString())) {
        post("/api/v1/page-errors", report, token());
      }
    },
  };
}
