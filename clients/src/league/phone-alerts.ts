/**
 * Phone alerts (docs/ALERTS.md): what the browser can do, turning this phone on and off,
 * and the server's calls (`/api/v1/alerts`). The browser is handed in, so tests can
 * stand in for it.
 */
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import { withTimeout } from "../core/timeout";
import { UNREACHABLE } from "../core/words";
import type { AlertsOut } from "../core/api.gen";
import { failure, LOAD_TIMEOUT_MS, request, UNEXPECTED, type LeagueFetch } from "./load";

export { BROWSER_TIMEOUT_MS, withTimeout } from "../core/timeout";

/** A browser's push subscription as the server takes it. */
export interface Device {
  readonly endpoint: string;
  readonly keys: { readonly p256dh: string; readonly auth: string };
}

export interface PushBrowser {
  /** An iPhone or iPad, where only a page added to the Home Screen can be alerted. */
  readonly ios: boolean;
  readonly installed: boolean;
  readonly supported: boolean;
  blocked(): boolean;
  /** This phone's subscription under `publicKey`, or `null`. */
  current(publicKey: string): Promise<Device | null>;
  /**
   * Ask for permission (call straight from a tap) and subscribe; `null`: refused. A
   * subscription already held is kept, as other leagues' alerts go to it, unless `renew`:
   * the server doesn't keep it, and a push service may have dropped it.
   */
  subscribe(publicKey: string, renew?: boolean): Promise<Device | null>;
  unsubscribe(): Promise<void>;
  /** Calls `heard` each time the worker says a test alert got here; returns the stop. */
  onTestArrived(heard: () => void): () => void;
}

export function keyBytes(publicKey: string): Uint8Array<ArrayBuffer> {
  const text = atob(publicKey.replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(text, (c) => c.charCodeAt(0));
}

function sameKey(held: ArrayBuffer | null | undefined, publicKey: string): boolean {
  if (held === null || held === undefined) return false;
  const mine = keyBytes(publicKey);
  const theirs = new Uint8Array(held);
  return theirs.length === mine.length && theirs.every((byte, i) => byte === mine[i]);
}

function device(subscription: PushSubscription): Device | null {
  const json = subscription.toJSON();
  const { p256dh, auth } = json.keys ?? {};
  if (json.endpoint === undefined || p256dh === undefined || auth === undefined) return null;
  return { endpoint: json.endpoint, keys: { p256dh, auth } };
}

/** The parts of `window` phone alerts use. */
export interface AlertsWindow {
  readonly navigator: {
    readonly userAgent: string;
    readonly maxTouchPoints?: number;
    readonly standalone?: boolean;
    readonly serviceWorker?: ServiceWorkerContainer;
  };
  readonly Notification?: {
    readonly permission: NotificationPermission;
    requestPermission(): Promise<NotificationPermission>;
  };
  readonly PushManager?: unknown;
  matchMedia(query: string): { readonly matches: boolean };
}

export function pushBrowser(win: AlertsWindow): PushBrowser {
  const { navigator } = win;
  const workers = navigator.serviceWorker;
  const notification = win.Notification;
  // An iPad says it is a Mac, but no Mac has a touch screen.
  const ios =
    /iPhone|iPad|iPod/.test(navigator.userAgent) ||
    (navigator.userAgent.includes("Macintosh") && (navigator.maxTouchPoints ?? 0) > 1);
  const held = async (): Promise<PushSubscription | null> => {
    const registration = await workers?.getRegistration("../");
    return (await registration?.pushManager.getSubscription()) ?? null;
  };
  return {
    ios,
    installed:
      navigator.standalone === true || win.matchMedia("(display-mode: standalone)").matches,
    supported: workers !== undefined && notification !== undefined && win.PushManager !== undefined,
    blocked: () => notification?.permission === "denied",
    current: (publicKey) =>
      withTimeout(
        held().then((s) =>
          s !== null && sameKey(s.options.applicationServerKey, publicKey) ? device(s) : null,
        ),
      ),
    async subscribe(publicKey, renew = false) {
      if (workers === undefined || notification === undefined) return null;
      // Before anything else: Safari only asks while the tap is being handled.
      if ((await notification.requestPermission()) !== "granted") return null;
      return withTimeout(
        (async () => {
          await workers.register("../sw.js", { scope: "../" });
          const registration = await workers.ready;
          const old = await registration.pushManager.getSubscription();
          if (old !== null && (renew || !sameKey(old.options.applicationServerKey, publicKey))) {
            await old.unsubscribe();
          }
          return device(
            await registration.pushManager.subscribe({
              userVisibleOnly: true,
              applicationServerKey: keyBytes(publicKey),
            }),
          );
        })(),
      );
    },
    async unsubscribe() {
      await withTimeout(held().then(async (s) => void (await s?.unsubscribe())));
    },
    onTestArrived(heard) {
      if (workers === undefined) return () => undefined;
      const listen = (event: MessageEvent): void => {
        if ((event.data as { type?: unknown } | null)?.type === "ontheclock-test-arrived") heard();
      };
      workers.addEventListener("message", listen);
      workers.startMessages();
      return () => workers.removeEventListener("message", listen);
    },
  };
}

export type Status =
  | { readonly kind: "ok"; readonly status: AlertsOut }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string }
  | { readonly kind: "stale"; readonly message: string };

export function loadAlerts(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<Status> {
  return request<Status>(
    fetchFn,
    baseUrl,
    token,
    "/api/v1/alerts",
    async (answer, sentToken) => {
      // Signed out is "needs-key" (the card stays away); any other failure says so.
      if (answer.status === 401) return failure(401, sentToken, UNEXPECTED);
      const body = answer.status === 200 ? await answer.json() : null;
      if (typeof body !== "object" || body === null || !("available" in body)) {
        return { kind: "problem", message: UNEXPECTED };
      }
      return { kind: "ok", status: body as AlertsOut };
    },
    timeoutMs,
  );
}

/** For a phone the push service dropped (`droppedAt`, epoch seconds): the person didn't
 * turn it off, and nothing else tells them its alerts have stopped. */
export function droppedWords(droppedAt: number): string {
  const day = new Date(droppedAt * 1000).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
  });
  return `Alerts to one of your phones stopped on ${day}. Turn them on again on that phone.`;
}

/** What `sendAlerts` says when no answer came: the change may or may not have been saved. */
export const LOST = UNREACHABLE;

/** A change on the server. `null`: done; else why not, in words. Never throws. */
export async function sendAlerts(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  path:
    | "devices"
    | "devices/check"
    | "devices/remove"
    | "test"
    | "leagues"
    | "leagues/leave"
    | "kinds"
    | "all"
    | "drafts"
    | "near"
    | "league-news"
    | "scores"
    | "off",
  body: object,
  timeoutMs = LOAD_TIMEOUT_MS,
  read?: (body: unknown) => void,
): Promise<string | null> {
  // A proxy cutting the connection behind it (502, 504): the change may well have been
  // saved, so it counts as no answer and the status is read back.
  const cut = (status: number): boolean => status === 502 || status === 504;
  try {
    // The race also gives up on a stand-in that ignores the abort.
    return await withTimeout(
      ask(
        fetchFn,
        baseUrl,
        token,
        `/api/v1/alerts/${path}`,
        { method: "POST", body: JSON.stringify(body), ownAnswer: cut },
        timeoutMs,
        async (answer): Promise<string | null> => {
          if (answer.status === 200) {
            read?.(await answer.json());
            return null;
          }
          const told = (await answer.json().catch(() => null)) as { detail?: unknown } | null;
          if (typeof told?.detail === "string") return told.detail;
          return cut(answer.status) ? LOST : UNEXPECTED;
        },
      ).then((got) => (unanswered(got) ? noAnswerProblem(got).message : got)),
      timeoutMs,
    );
  } catch {
    return LOST;
  }
}

/**
 * Whether the server keeps this phone for this account. Opening a page only asks: a phone
 * is saved by a tap, so turning alerts off on all phones holds. `why`: it couldn't be told
 * (`null` when no answer came).
 */
export async function phoneKept(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  held: Device,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<boolean | { readonly why: string | null }> {
  let kept = false;
  const problem = await sendAlerts(
    fetchFn,
    baseUrl,
    token,
    "devices/check",
    { endpoint: held.endpoint },
    timeoutMs,
    (body) => {
      kept = (body as { kept?: unknown } | null)?.kept === true;
    },
  );
  if (problem === null) return kept;
  return { why: problem === LOST ? null : problem };
}

/** What `/alerts/all` is sent: the switch, with the Sleeper name and the time zone. */
export function allBody(username: string | null, on: boolean, waivers: boolean): object {
  return {
    on,
    waivers: on && waivers,
    username: username ?? "",
    timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
  };
}

export const BLOCKED =
  "Notifications are blocked for Handcuff. Allow them in your phone's settings, then try again.";
/** The same on a computer, where the setting is the browser's. */
export const BLOCKED_ON_A_COMPUTER = BLOCKED.replace("your phone's", "your browser's");

export function blockedText(): string {
  const touch = typeof matchMedia === "function" && matchMedia("(pointer: coarse)").matches;
  return touch ? BLOCKED : BLOCKED_ON_A_COMPUTER;
}

export const FAILED = "This browser couldn't turn alerts on. Try again in a moment.";
export const TEST_SENT = "Sent. It should arrive in a few seconds.";
export const ARRIVED = "It arrived.";
export const NOT_ARRIVED =
  "It hasn't arrived yet. Check that notifications for Handcuff are allowed in your phone's " +
  "settings, and that Focus or Do Not Disturb is off.";
export const ARRIVAL_MS = 15_000;
export const SAVED = "Saved.";

export interface TestWatch {
  /** Whether the test alert got here within `ms` of this call, or before it. */
  arrived(ms?: number): Promise<boolean>;
  /** Stop listening (the page is left, or something else was pressed): no answer then. */
  stop(): void;
}

/** Listens for the test alert. Start before asking for it: it can beat the answer. */
export function watchTest(browser: PushBrowser): TestWatch {
  let got = false;
  let heard = (): void => undefined;
  let stopped = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const unlisten = browser.onTestArrived(() => {
    got = true;
    heard();
  });
  const stop = (): void => {
    clearTimeout(timer);
    heard = () => undefined;
    unlisten();
  };
  return {
    stop: () => {
      stopped = true;
      stop();
    },
    arrived: (ms = ARRIVAL_MS) =>
      new Promise((resolve) => {
        if (stopped) return;
        const done = (): void => {
          stop();
          resolve(got);
        };
        if (got) return void done();
        heard = done;
        timer = setTimeout(done, ms);
      }),
  };
}
