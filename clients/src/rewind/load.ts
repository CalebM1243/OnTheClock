/**
 * Reading draft rewinds from the server (`GET /api/v1/rewind/sleeper/drafts?user=` and
 * `GET /api/v1/rewind/sleeper/{draft}?user=`), and what each answer means for the page.
 * No browser globals here: the page passes its own `fetch`.
 */
import { readableDetail } from "../site/problem-words";
import { hostAnswered, SERVER_OFF } from "../core/host-answer";
import type { DraftRewindOut, RewindDraftOut } from "../core/api.gen";
import { checkServerUrl } from "../core/server-url";
import { NEEDS_HTTPS } from "../stats/load";

export type RewindFetch = (
  url: string,
  init: { headers: Record<string, string>; signal?: AbortSignal; credentials?: "same-origin" },
) => Promise<{ status: number; json(): Promise<unknown> }>;

type Failure =
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

export type LoadedDrafts =
  { readonly kind: "ok"; readonly drafts: readonly RewindDraftOut[] } | Failure;
export type LoadedSeasons = { readonly kind: "ok"; readonly seasons: readonly string[] } | Failure;
export type LoadedRewind = { readonly kind: "ok"; readonly rewind: DraftRewindOut } | Failure;

/** A rewind's first read of a season fetches its stats: give it time. */
export const REWIND_TIMEOUT_MS = 90_000;
export const LIST_TIMEOUT_MS = 30_000;
const USERNAME = /^[A-Za-z0-9_]{1,40}$/;
const DRAFT_ID = /^\d{1,25}$/;
const UNEXPECTED = "The server's answer wasn't what this page expects.";

export function validUsername(input: string): boolean {
  return USERNAME.test(input.trim());
}

type Answer = { status: number; json(): Promise<unknown> };

async function request<R>(
  fetchFn: RewindFetch,
  baseUrl: string,
  token: string,
  path: string,
  read: (answer: Answer) => Promise<R | Failure>,
  timeoutMs: number,
): Promise<R | Failure> {
  const secure = checkServerUrl(baseUrl).ok;
  const headers: Record<string, string> = { Accept: "application/json" };
  if (token !== "" && secure) headers.Authorization = `Bearer ${token}`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const answer = await fetchFn(`${baseUrl}${path}`, {
      headers,
      signal: controller.signal,
      credentials: "same-origin",
    });
    if (await hostAnswered(answer)) return { kind: "problem", message: SERVER_OFF };
    if (answer.status === 401) {
      if (!secure) return { kind: "problem", message: NEEDS_HTTPS };
      return { kind: "needs-key", wrongKey: token !== "" };
    }
    return await read(answer);
  } catch {
    return { kind: "problem", message: "Couldn't reach the server. Try again in a moment." };
  } finally {
    clearTimeout(timer);
  }
}

/** The server's own words for a refusal (they are written for people), or a plain
 * line for the status. */
async function problem(answer: Answer): Promise<Failure> {
  let detail: unknown;
  try {
    detail = ((await answer.json()) as { detail?: unknown } | null)?.detail;
  } catch {
    detail = null;
  }
  const words = readableDetail(answer.status, detail);
  switch (answer.status) {
    case 404:
    case 409:
    case 422:
    case 503:
      return { kind: "problem", message: words ?? `The server answered ${answer.status}.` };
    case 429:
      return { kind: "problem", message: words ?? "Too many tries from here. Wait a minute." };
    case 504:
      return { kind: "problem", message: "The rewind took too long. Try again in a minute." };
    default:
      return { kind: "problem", message: `The server answered ${answer.status}. Try again soon.` };
  }
}

/** The seasons the server has files for (`GET /api/v1/rewind`); an empty list means no
 * draft can be replayed yet. Never throws. */
export function loadSeasons(
  fetchFn: RewindFetch,
  baseUrl: string,
  token: string,
  timeoutMs = LIST_TIMEOUT_MS,
): Promise<LoadedSeasons> {
  return request<LoadedSeasons>(
    fetchFn,
    baseUrl,
    token,
    "/api/v1/rewind",
    async (answer) => {
      if (answer.status !== 200) return problem(answer);
      const body = await answer.json();
      return Array.isArray(body) && body.every((one) => typeof one === "string")
        ? { kind: "ok", seasons: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    timeoutMs,
  );
}

/** The person's finished Sleeper drafts of the seasons rewinds cover. Never throws. */
export function loadDrafts(
  fetchFn: RewindFetch,
  baseUrl: string,
  token: string,
  username: string,
  timeoutMs = LIST_TIMEOUT_MS,
): Promise<LoadedDrafts> {
  const path = `/api/v1/rewind/sleeper/drafts?user=${encodeURIComponent(username.trim())}`;
  return request<LoadedDrafts>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer) => {
      if (answer.status !== 200) return problem(answer);
      const body = await answer.json();
      return Array.isArray(body) && body.every(looksLikeDraft)
        ? { kind: "ok", drafts: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    timeoutMs,
  );
}

/** One draft rewound for the person's team. Never throws. */
export function loadRewind(
  fetchFn: RewindFetch,
  baseUrl: string,
  token: string,
  draftId: string,
  username: string,
  timeoutMs = REWIND_TIMEOUT_MS,
): Promise<LoadedRewind> {
  if (!DRAFT_ID.test(draftId)) {
    return Promise.resolve({ kind: "problem", message: "That isn't a Sleeper draft id." });
  }
  const path =
    `/api/v1/rewind/sleeper/${encodeURIComponent(draftId)}` +
    `?user=${encodeURIComponent(username.trim())}`;
  return request<LoadedRewind>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer) => {
      if (answer.status !== 200) return problem(answer);
      const body = await answer.json();
      return looksLikeRewind(body)
        ? { kind: "ok", rewind: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    timeoutMs,
  );
}

export function looksLikeDraft(value: unknown): value is RewindDraftOut {
  if (typeof value !== "object" || value === null) return false;
  const draft = value as Record<string, unknown>;
  return (
    typeof draft.draftId === "string" &&
    DRAFT_ID.test(draft.draftId) &&
    typeof draft.season === "string" &&
    (draft.problem === null || typeof draft.problem === "string")
  );
}

export function looksLikeRewind(value: unknown): value is DraftRewindOut {
  if (typeof value !== "object" || value === null) return false;
  const rewind = value as Record<string, unknown>;
  return (
    Array.isArray(rewind.picks) &&
    typeof rewind.totals === "object" &&
    rewind.totals !== null &&
    typeof rewind.seat === "number" &&
    typeof rewind.strategy === "string"
  );
}

/** How each way of scoring is named on the page, the fair one first. */
export const LINEUPS: readonly { readonly key: string; readonly label: string }[] = [
  { key: "wire", label: "Lineups by projection, waiver fill-ins" },
  { key: "projected", label: "Lineups by projection" },
  { key: "best", label: "Best ball (hindsight)" },
];

export function signed(value: number, digits = 1): string {
  const text = Math.abs(value).toFixed(digits);
  if (Number(text) === 0) return text;
  return value > 0 ? `+${text}` : `−${text}`;
}

export function percent(value: number | null): string {
  return value === null ? "–" : `${Math.round(value * 100)}%`;
}

/** "1st", "2nd", "3.5th" (a shared place). */
export function place(value: number): string {
  if (!Number.isInteger(value)) return `${value.toFixed(1)}th`;
  const tens = value % 100;
  if (tens >= 11 && tens <= 13) return `${value}th`;
  const suffix = ["th", "st", "nd", "rd"][value % 10] ?? "th";
  return `${value}${suffix}`;
}

/** When a draft was held, in words ("27 Aug 2025"). */
export function heldOn(startedAt: number | null): string {
  if (startedAt === null) return "date unknown";
  return new Date(startedAt).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
}
