/**
 * Whether the server offers Sign in with Google, and whether this browser is signed in:
 * one `GET /auth/me` per page load, shared by everything on the page that needs it.
 *
 * It never blocks anything: a page shows its access-key form at once and swaps in the
 * Google button only when the answer arrives. An answer that is slow (over 6 seconds),
 * failed or nonsense counts as "not offered", and is asked again the next time a form
 * shows, so a server that was briefly down doesn't hide the button for the rest of the visit.
 */
import { useEffect, useState } from "preact/hooks";

import { fetchEarly } from "../core/early";
import { seenMark } from "../league/choice";
import { noteSignedIn } from "./signed-in-note";

export interface AccountProbe {
  /** The server offers Sign in with Google. */
  readonly google: boolean;
  /** This browser has a live Google session. */
  readonly signedIn: boolean;
  /** Who may open an account: by invitation only, anyone, or nobody new for now (full).
   * A server that doesn't say is taken as invitation only, the safe reading. */
  readonly signup: Signup;
  /** The server lets the public front page show the replay results (off unless it says so). */
  readonly frontResults: boolean;
  /** Someone signed out may try a draft (the `try_draft` switch is open to all). */
  readonly tryDraft?: true;
}

export type Signup = "invite" | "open" | "full";

/** The server's `signup`, or "invite" for anything else it might say. */
export function signupOf(value: unknown): Signup {
  return value === "open" || value === "full" ? value : "invite";
}

export const PROBE_TIMEOUT_MS = 6000;

type ProbeFetch = (url: string, init: RequestInit) => Promise<Response>;

let pending: Promise<AccountProbe | null> | null = null;
/** The last answer, so that a part of the page drawn later starts from it. */
let last: AccountProbe | null | undefined;
/** Whose session it is, as a short mark (never the address itself). */
let mark: string | null = null;

/** The mark of the Google account signed in here, for what this browser keeps for it
 * (league/kept.ts); `null` until the server has said, and when nobody is. */
export function accountMark(): string | null {
  return mark;
}

/** Forget the answer so the next ask goes to the server (tests, and after a failure). */
export function forgetAccountProbe(): void {
  pending = null;
  last = undefined;
  mark = null;
}

async function ask(fetchFn: ProbeFetch, timeoutMs: number): Promise<AccountProbe | null> {
  const controller = new AbortController();
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<null>((resolve) => {
    timer = setTimeout(() => {
      controller.abort();
      resolve(null);
    }, timeoutMs);
  });
  const answered = (async (): Promise<AccountProbe | null> => {
    const answer = await fetchFn("/auth/me", {
      credentials: "same-origin",
      cache: "no-store",
      signal: controller.signal,
    });
    if (!answer.ok) return null;
    const body: unknown = await answer.json();
    if (typeof body !== "object" || body === null) return null;
    const record = body as Record<string, unknown>;
    const whose = record.signedIn === true && typeof record.email === "string";
    mark = whose ? seenMark(`google:${record.email as string}`) : null;
    return {
      google: record.google === true,
      signedIn: record.signedIn === true,
      signup: signupOf(record.signup),
      frontResults: record.frontResults === true,
      ...(Array.isArray(record.features) && record.features.includes("try_draft")
        ? { tryDraft: true as const }
        : {}),
    };
  })().catch(() => null);
  try {
    return await Promise.race([answered, late]);
  } finally {
    clearTimeout(timer);
  }
}

function remember(signedIn: boolean): void {
  try {
    noteSignedIn(window.localStorage, signedIn);
  } catch {
    // No window (a test), or blocked storage: the next page finds out for itself.
  }
}

/** The shared answer (null: the server can't say). Never throws. */
export function probeAccount(
  fetchFn: ProbeFetch | undefined = typeof fetch === "function" ? fetchEarly : undefined,
  timeoutMs = PROBE_TIMEOUT_MS,
): Promise<AccountProbe | null> {
  if (pending !== null) return pending;
  if (fetchFn === undefined) return Promise.resolve(null);
  const asked = ask(fetchFn, timeoutMs).then((found) => {
    if (found === null && pending === asked) pending = null;
    if (found !== null && pending === asked) last = found;
    // The next visit can then ask for the person's league at once (early-start.ts).
    if (found !== null) remember(found.signedIn);
    return found;
  });
  pending = asked;
  return asked;
}

/** Start pages as if the server had already not said, so that nothing waits for it
 * (tests of the pages themselves). */
export function skipAccountWait(): void {
  last = null;
}

/** `undefined` while the server is being asked, then its answer, or `null` where it
 * can't say. */
export function useProbeState(): AccountProbe | null | undefined {
  const [found, setFound] = useState<AccountProbe | null | undefined>(last);
  useEffect(() => {
    let live = true;
    void probeAccount().then((answer) => {
      if (live) setFound(answer);
    });
    return () => {
      live = false;
    };
  }, []);
  return found;
}

/** The server's answer once it arrives; `null` until then, and for good if it never does. */
export function useAccountProbe(): AccountProbe | null {
  return useProbeState() ?? null;
}

const NEXT = /^\/app\/[A-Za-z0-9/_-]*(\?try=[0-9a-f]{16}\.[0-3]{4})?$/;

/** The server's sign-in address, coming back to `path` (a page under /app/) after. No
 * hash, and no query but a tried draft's (`?try=`, see try/link.ts). Anything else comes
 * back to the app's front page. */
export function googleStartHref(path: string): string {
  return startHref(NEXT.test(path) ? path : "/app/");
}

/** The tag of a link like `/app/?from=reddit` (issue #1160), lower case, or `null`. The
 * report page's `from` is a page of this site, and Practice's `from` beside a `slot` is
 * a draft: neither is a tag. The server checks it again. */
export function linkTag(pathname: string, search: string): string | null {
  const query = new URLSearchParams(search);
  const [value, ...more] = query.getAll("from");
  if (value === undefined || more.length > 0 || !/^[A-Za-z0-9-]{1,24}$/.test(value)) return null;
  if (pathname.startsWith("/app/problem/") || query.has("slot")) return null;
  const tag = value.toLowerCase();
  return ["direct", "extension", "other"].includes(tag) ? null : tag;
}

/** The sign-in address that comes back to `next`, carrying this page's link tag. It is
 * read from the address each time, so nothing is stored in the browser. */
export function startHref(next: string): string {
  const query = new URLSearchParams({ next });
  const tag = typeof location === "undefined" ? null : linkTag(location.pathname, location.search);
  if (tag !== null) query.set("from", tag);
  return `/auth/google/start?${query}`;
}

/** Where this page is, as `googleStartHref` wants it. */
export function currentPath(): string {
  if (typeof location === "undefined") return "/app/";
  const { pathname, search } = location;
  const kept = `${pathname}?try=${new URLSearchParams(search).get("try")}`;
  return NEXT.test(kept) ? kept : pathname;
}
