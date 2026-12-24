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

export interface AccountProbe {
  /** The server offers Sign in with Google. */
  readonly google: boolean;
  /** This browser has a live Google session. */
  readonly signedIn: boolean;
  /** Who may open an account: by invitation only, anyone, or nobody new for now (full).
   * A server that doesn't say is taken as invitation only, the safe reading. */
  readonly signup: Signup;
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

/** Forget the answer so the next ask goes to the server (tests, and after a failure). */
export function forgetAccountProbe(): void {
  pending = null;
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
    return {
      google: record.google === true,
      signedIn: record.signedIn === true,
      signup: signupOf(record.signup),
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

/** The shared answer (null: the server can't say). Never throws. */
export function probeAccount(
  fetchFn: ProbeFetch | undefined = typeof fetch === "function" ? fetch : undefined,
  timeoutMs = PROBE_TIMEOUT_MS,
): Promise<AccountProbe | null> {
  if (pending !== null) return pending;
  if (fetchFn === undefined) return Promise.resolve(null);
  const asked = ask(fetchFn, timeoutMs).then((found) => {
    if (found === null && pending === asked) pending = null;
    return found;
  });
  pending = asked;
  return asked;
}

/** The server's answer once it arrives; `null` until then, and for good if it never does. */
export function useAccountProbe(): AccountProbe | null {
  const [found, setFound] = useState<AccountProbe | null>(null);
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

const NEXT = /^\/app\/[A-Za-z0-9/_-]*(\?try=[0-9a-f]{16}\.[0-3]{4})?$/;

/** The server's sign-in address, coming back to `path` (a page under /app/) after. No
 * hash, and no query but a tried draft's (`?try=`, see try/link.ts). Anything else comes
 * back to the app's front page. */
export function googleStartHref(path: string): string {
  return `/auth/google/start?${new URLSearchParams({ next: NEXT.test(path) ? path : "/app/" })}`;
}

/** Where this page is, as `googleStartHref` wants it. */
export function currentPath(): string {
  if (typeof location === "undefined") return "/app/";
  const { pathname, search } = location;
  const kept = `${pathname}?try=${new URLSearchParams(search).get("try")}`;
  return NEXT.test(kept) ? kept : pathname;
}
