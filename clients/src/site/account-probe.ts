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

import { browserStore } from "./browser-store";
import {
  forgetAccountMark,
  noteExtension,
  noteSignedIn,
  ranOut,
  wasSignedIn,
} from "./signed-in-note";
import { fetchEarly } from "../core/early";
import { seenMark } from "../league/choice";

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
  /** The results and Strategies pages open without signing in. */
  readonly statsPublic?: true;
  /** Someone signed out may try a draft (the `try_draft` switch is open to all). */
  readonly tryDraft?: true;
  /** Finished Sleeper drafts can be graded from their link (the `grade_draft` switch). */
  readonly gradeDraft?: true;
  /** This account may use Yahoo leagues (the `yahoo_leagues` switch). */
  readonly yahoo?: true;
  /** The browser extension has signed in to this account. */
  readonly extension?: true;
  /** This account may set an ESPN lineup from the Lineup page (the `espn_lineup_write` switch). */
  readonly espnLineup?: true;
  /** It may order that from a phone too (the `espn_lineup_phone` switch). */
  readonly espnPhone?: true;
  /** This account may send a week recap as a link (the `recap_link` switch). */
  readonly recapLink?: true;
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
/** The parts of the page drawn from the answer, told when it is asked again. */
const drawn = new Set<(found: AccountProbe) => void>();
/** The server says nobody is signed in where this browser was: the sign-in ran out. */
let ended = false;

/** Whether to say the sign-in ran out, rather than greet a stranger. */
export function signInEnded(): boolean {
  return ended;
}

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
  ended = false;
  mark = null;
}

/** The switches that are on for this account, as the pages read them. */
function featuresOf(value: unknown): Partial<AccountProbe> {
  const on = (name: string): boolean => Array.isArray(value) && value.includes(name);
  return {
    ...(on("try_draft") ? { tryDraft: true as const } : {}),
    ...(on("grade_draft") ? { gradeDraft: true as const } : {}),
    ...(on("yahoo_leagues") ? { yahoo: true as const } : {}),
    ...(on("espn_lineup_write") ? { espnLineup: true as const } : {}),
    ...(on("espn_lineup_phone") ? { espnPhone: true as const } : {}),
    ...(on("recap_link") ? { recapLink: true as const } : {}),
  };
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
    mark = whose ? markFor(record.email) : null;
    return {
      google: record.google === true,
      signedIn: record.signedIn === true,
      signup: signupOf(record.signup),
      frontResults: record.frontResults === true,
      ...(record.statsPublic === true ? { statsPublic: true as const } : {}),
      ...featuresOf(record.features),
      ...(record.extension === true ? { extension: true as const } : {}),
    };
  })().catch(() => null);
  try {
    return await Promise.race([answered, late]);
  } finally {
    clearTimeout(timer);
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
    if (found !== null && pending === asked) {
      last = found;
      const store = browserStore();
      ended = !found.signedIn && (wasSignedIn(store) || ranOut(store));
      noteSignedIn(store, found.signedIn, mark);
      noteExtension(store, found.extension === true);
      // Read by site search (Jump.tsx).
      if (found.gradeDraft && typeof document !== "undefined")
        document.documentElement.dataset.grades = "true";
      for (const tell of drawn) tell(found);
    }
    return found;
  });
  pending = asked;
  return asked;
}

/** A new ask, for a page the server turned away after saying someone was signed in: the
 * sign-in may have run out while the page was open. One at a time. */
export function askAccountAgain(): Promise<AccountProbe | null> {
  if (last !== undefined) pending = null;
  last = undefined;
  return probeAccount();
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
    drawn.add(setFound);
    return () => {
      live = false;
      drawn.delete(setFound);
    };
  }, []);
  return found;
}

/** The answer the server has given by now, `null` without one. Asks nothing. */
export const knownProbe = (): AccountProbe | null => last ?? null;

/** The same for a drawn part, which is drawn again when some other part's ask is answered. */
export function useKnownProbe(): AccountProbe | null {
  const [found, setFound] = useState<AccountProbe | null | undefined>(last);
  useEffect(() => {
    setFound(last);
    drawn.add(setFound);
    return () => void drawn.delete(setFound);
  }, []);
  return found ?? null;
}

/** The server's answer once it arrives; `null` until then, and for good if it never does. */
export function useAccountProbe(): AccountProbe | null {
  return useProbeState() ?? null;
}

const NEXT =
  /^\/app\/[A-Za-z0-9/_-]*(\?try=[0-9a-f]{16}\.[0-3]{4}|\?draft=(\d{1,25}|(espn|practice)-[0-9a-f]{32}))?$/;
/** A question on "Who should I start?" (start/load.ts). */
const ASKED =
  /^\/app\/start\/\?players=[A-Za-z0-9]{1,8}(\.[A-Za-z0-9]{1,8}){0,3}(&scoring=(half|std))?(&passTd=6)?(&te=(0\.5|1))?$/;

/** A trade on its way to Dynasty values (core/trade-carry.ts). */
const CARRIED =
  /^\/app\/dynasty\/\?(give=\d{1,12}(\.\d{1,12}){0,11}(&get=\d{1,12}(\.\d{1,12}){0,11})?|get=\d{1,12}(\.\d{1,12}){0,11})$/;

/** The mark for an address the server named (never kept itself). */
export function markFor(email: unknown): string | null {
  return typeof email === "string" ? seenMark(`google:${email}`) : null;
}

/** A tap on any sign-in link drops the last account's mark. Every page with such a link
 * loads this file. */
export function watchSignInLinks(doc: Document): void {
  doc.addEventListener(
    "click",
    (event) => {
      const target = event.target as Element | null;
      if (target?.closest?.('a[href*="/auth/google/start"]')) forgetAccountMark(browserStore());
    },
    true,
  );
}
if (typeof document !== "undefined") watchSignInLinks(document);

/** The server's sign-in address, coming back to `path` (a page under /app/) after. No
 * hash, and no query but a tried draft's (`?try=`, see try/link.ts), a followed one's
 * (`?draft=`, a shared link) or a question on who to start. Anything else comes back to the app's front page. */
export function googleStartHref(path: string): string {
  return startHref([NEXT, ASKED, CARRIED].some((ok) => ok.test(path)) ? path : "/app/");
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
  const whole = `${pathname}${search}`;
  if (ASKED.test(whole) || CARRIED.test(whole)) return whole;
  // A followed draft lives at the draft page only.
  const name = pathname === "/app/" ? "draft" : "try";
  const kept = `${pathname}?${name}=${new URLSearchParams(search).get(name)}`;
  return NEXT.test(kept) ? kept : pathname;
}
