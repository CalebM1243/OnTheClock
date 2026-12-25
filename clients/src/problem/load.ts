/**
 * The report page's logic with no browser globals: the one object a report is sent as,
 * the list "Sent with your report" drawn from that same object, and the three calls
 * (does the server take reports, who is signed in, send). The page passes its own `fetch`.
 */
import { UNREACHABLE } from "../core/words";
import type { MyReport, ProblemIn, ProblemsAbout } from "../core/api.gen";
import { isHostAnswer, SERVER_OFF } from "../core/host-answer";
import { checkServerUrl } from "../core/server-url";
import {
  clientWords,
  fromWords,
  isProblemFrom,
  type ClientFacts,
  type ProblemFrom,
} from "../site/problem-from";

export const PROBLEMS_PATH = "/api/v1/problems";
export const MAX_TEXT = 2000;
export const LOAD_TIMEOUT_MS = 15_000;

/** Short enough for one line each on the narrowest phone, under "What is it?". */
export const KINDS = [
  { id: "wrong", label: "Wrong" },
  { id: "off", label: "Looks off" },
  { id: "idea", label: "An idea" },
] as const;
export type Kind = (typeof KINDS)[number]["id"];

export type ProblemFetch = (
  url: string,
  init: {
    method?: "GET" | "POST";
    headers: Record<string, string>;
    body?: string;
    signal?: AbortSignal;
    credentials: "same-origin";
  },
) => Promise<{ status: number; json(): Promise<unknown> }>;

/** What the person fills in. */
export interface Draft {
  readonly kind: Kind;
  readonly text: string;
  readonly mayEmail: boolean;
}

/** What the page works out by itself. */
export interface Context {
  readonly from: ProblemFrom;
  /** The server's version, `unknown` while it can't say. */
  readonly version: string;
  readonly extension: string;
  readonly client: ClientFacts;
  readonly width: number;
  readonly height: number;
}

/** The report, exactly as it is sent. The list on the page is drawn from this object. */
export function buildReport(draft: Draft, context: Context, signedInWithEmail: boolean): ProblemIn {
  return {
    kind: draft.kind,
    text: draft.text.trim(),
    from: context.from,
    mayEmail: signedInWithEmail && draft.mayEmail,
    version: context.version,
    extension: context.extension,
    browser: context.client.browser,
    browserVersion: context.client.browserVersion,
    system: context.client.system,
    width: context.width,
    height: context.height,
  };
}

export interface Row {
  readonly label: string;
  readonly value: string;
}

/** The list under "Sent with your report", read from the report to be sent: the page,
 * the version, the browser and the window. `account`: the report is sent with the
 * signed-in account, so it can be deleted with it. */
export function sentRows(report: ProblemIn, account: boolean): readonly Row[] {
  const page = isProblemFrom(report.from) ? fromWords(report.from) : "Other page";
  const client: ClientFacts = {
    browser: report.browser as ClientFacts["browser"],
    browserVersion: report.browserVersion,
    system: report.system as ClientFacts["system"],
  };
  const rows: Row[] = [
    { label: "Page", value: page },
    {
      label: "Version",
      value:
        report.extension === ""
          ? report.version
          : `${report.version} (extension ${report.extension})`,
    },
    { label: "Browser", value: clientWords(client) },
    { label: "Window", value: `${report.width} x ${report.height}` },
  ];
  if (account) rows.push({ label: "Account", value: "yours, so we can delete the report with it" });
  return rows;
}

// ------------------------------------------------------------------ the calls

const UNREACHABLE = "Couldn't reach the server. Try again in a moment.";

async function call(
  fetchFn: ProblemFetch,
  url: string,
  init: { method: "GET" | "POST"; headers: Record<string, string>; body?: string },
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<{ status: number; body: unknown } | null> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const answer = await fetchFn(url, {
      ...init,
      signal: controller.signal,
      credentials: "same-origin",
    });
    let body: unknown = null;
    try {
      body = await answer.json();
    } catch {
      body = null;
    }
    return { status: answer.status, body };
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

function headers(token: string | null, baseUrl: string, json: boolean): Record<string, string> {
  const found: Record<string, string> = { Accept: "application/json" };
  // The key goes only to a server the dashboard would send it to; a signed-in browser's
  // cookie goes along on its own (same origin only).
  if (token !== null && token !== "" && checkServerUrl(baseUrl).ok)
    found.Authorization = `Bearer ${token}`;
  if (json) found["Content-Type"] = "application/json";
  return found;
}

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === "object" && value !== null ? (value as Record<string, unknown>) : null;
}

/** The server's version and whether it takes reports; null when it can't say. */
export async function loadAbout(
  fetchFn: ProblemFetch,
  baseUrl: string,
): Promise<ProblemsAbout | null> {
  const answer = await call(fetchFn, `${baseUrl}${PROBLEMS_PATH}/about`, {
    method: "GET",
    headers: headers(null, baseUrl, false),
  });
  const body = record(answer?.body);
  if (answer === null || answer.status !== 200 || body === null) return null;
  if (typeof body.version !== "string" || typeof body.on !== "boolean") return null;
  if (!/^[0-9A-Za-z.]{1,16}$/.test(body.version)) return null;
  return { version: body.version, on: body.on };
}

function ownReport(value: unknown): MyReport | null {
  const found = record(value);
  if (found === null) return null;
  const { at, kind, text, handledAt } = found;
  if (typeof at !== "string" || Number.isNaN(Date.parse(at))) return null;
  if (typeof kind !== "string" || typeof text !== "string") return null;
  if (handledAt !== null && (typeof handledAt !== "string" || Number.isNaN(Date.parse(handledAt))))
    return null;
  return { at, kind, text, handledAt };
}

/** The signed-in person's own reports, newest first; none when it can't be read (the list
 * is extra: it never puts an error over the form). `token`: the saved key, when it is the
 * way in. */
export async function loadMine(
  fetchFn: ProblemFetch,
  baseUrl: string,
  token: string | null,
): Promise<readonly MyReport[]> {
  const answer = await call(fetchFn, `${baseUrl}${PROBLEMS_PATH}/mine`, {
    method: "GET",
    headers: headers(token, baseUrl, false),
  });
  const list = record(answer?.body)?.reports;
  if (answer?.status !== 200 || !Array.isArray(list)) return [];
  return list.map(ownReport).filter((found) => found !== null);
}

/** "Jan 12", in the reader's own time zone. */
export function shortDay(stamp: string): string {
  return new Date(stamp).toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

export interface Who {
  /** The report will be sent with an account (signed in, or a saved key that works). */
  readonly account: boolean;
  /** Signed in with an email address: "you may email me" can be offered. */
  readonly email: boolean;
  /** The saved key is the way in (a wrong one is left out so the cookie can work). */
  readonly useKey: boolean;
}

/** Who a report would be sent as, found the way the server will find it. */
export async function loadWho(fetchFn: ProblemFetch, baseUrl: string, token: string): Promise<Who> {
  const keyed = headers(token, baseUrl, false);
  let useKey = keyed.Authorization !== undefined;
  let access = await call(fetchFn, `${baseUrl}/api/v1/access`, { method: "GET", headers: keyed });
  if (useKey && access !== null && access.status === 401) {
    useKey = false;
    access = await call(fetchFn, `${baseUrl}/api/v1/access`, {
      method: "GET",
      headers: headers(null, baseUrl, false),
    });
  }
  const account = access?.status === 200 && typeof record(access.body)?.account === "string";
  const me = await call(fetchFn, `${baseUrl}/auth/me`, {
    method: "GET",
    headers: headers(null, baseUrl, false),
  });
  const mine = record(me?.body);
  const email = account && mine?.signedIn === true && typeof mine.email === "string";
  return { account, email, useKey: useKey && account };
}

export type SendResult =
  { readonly kind: "sent" } | { readonly kind: "refused"; readonly message: string };

function reasonFor(status: number, body: unknown): string {
  const detail = record(body)?.detail;
  if (typeof detail === "string" && detail !== "") return detail;
  if (status === 422) return "Please check what you wrote and try again.";
  if (status === 413) return "That report is too big to send.";
  if (status === 403) return "That didn't come from this site's own page. Open the page again.";
  return `The report could not be sent (error ${status}). Try again in a moment.`;
}

/** Send the report. A refusal says why and keeps nothing: the text stays in the box. */
export async function sendReport(
  fetchFn: ProblemFetch,
  baseUrl: string,
  token: string | null,
  report: ProblemIn,
): Promise<SendResult> {
  const answer = await call(fetchFn, `${baseUrl}${PROBLEMS_PATH}`, {
    method: "POST",
    headers: headers(token, baseUrl, true),
    body: JSON.stringify(report),
  });
  if (answer === null) return { kind: "refused", message: UNREACHABLE };
  if (isHostAnswer(answer.status, answer.body ?? undefined))
    return { kind: "refused", message: SERVER_OFF };
  if (answer.status === 201) return { kind: "sent" };
  return { kind: "refused", message: reasonFor(answer.status, answer.body) };
}
