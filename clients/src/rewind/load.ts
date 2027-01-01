/**
 * Reading draft rewinds from the server (`GET /api/v1/rewind/sleeper/drafts?user=` and
 * `GET /api/v1/rewind/sleeper/{draft}?user=`), and what each answer means for the page.
 * No browser globals here: the page passes its own `fetch`.
 */
import { readableDetail } from "../site/problem-words";
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import { BAD_ANSWER, NEEDS_HTTPS, errorText } from "../core/words";
import type { DraftRewindOut, RewindDraftOut } from "../core/api.gen";

export type RewindFetch = (
  url: string,
  init: { headers: Record<string, string>; signal?: AbortSignal; credentials?: "same-origin" },
) => Promise<{ status: number; json(): Promise<unknown> }>;

export type Failure =
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

/** Where a draft was held: a Sleeper draft is read by its id, an ESPN league's by the
 * league and the season, from what the extension sent. */
export type Site = "sleeper" | "espn";

export type SiteDraft = RewindDraftOut & { readonly site: Site };

/** What a rewind or a best team is asked for: `draftId` is the league's id on ESPN. */
export interface DraftRef {
  readonly site: Site;
  readonly draftId: string;
  readonly season: string;
}

export const SITE_NAMES: Readonly<Record<Site, string>> = { sleeper: "Sleeper", espn: "ESPN" };

export type LoadedDrafts =
  { readonly kind: "ok"; readonly drafts: readonly RewindDraftOut[] } | Failure;
export type LoadedSeasons = { readonly kind: "ok"; readonly seasons: readonly string[] } | Failure;
export type LoadedRewind =
  | {
      readonly kind: "ok";
      /** `notes`: what an ESPN answer says about how it was read. */
      readonly rewind: DraftRewindOut & { readonly notes?: readonly string[] };
    }
  | Failure;

/** A rewind's first read of a season fetches its stats: give it time. */
export const REWIND_TIMEOUT_MS = 90_000;
export const LIST_TIMEOUT_MS = 30_000;
const USERNAME = /^[A-Za-z0-9_]{1,40}$/;
const DRAFT_ID = /^\d{1,25}$/;
const UNEXPECTED = BAD_ANSWER;

export function validUsername(input: string): boolean {
  return USERNAME.test(input.trim());
}

type Answer = { status: number; json(): Promise<unknown> };

export async function request<R>(
  fetchFn: RewindFetch,
  baseUrl: string,
  token: string,
  path: string,
  read: (answer: Answer) => Promise<R | Failure>,
  timeoutMs: number,
): Promise<R | Failure> {
  const got = await ask(
    fetchFn,
    baseUrl,
    token,
    path,
    {},
    timeoutMs,
    async (answer, { secure }): Promise<R | Failure> => {
      if (answer.status === 401) {
        if (!secure) return { kind: "problem", message: NEEDS_HTTPS };
        return { kind: "needs-key", wrongKey: token !== "" };
      }
      return await read(answer);
    },
  );
  return unanswered(got) ? noAnswerProblem(got) : got;
}

/** The server's own words for a refusal (they are written for people), or a plain
 * line for the status. */
export async function problem(answer: Answer): Promise<Failure> {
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
      return { kind: "problem", message: words ?? errorText(answer.status) };
    case 429:
      return { kind: "problem", message: words ?? "Too many tries from here. Wait a minute." };
    case 504:
      return { kind: "problem", message: "The rewind took too long. Try again in a minute." };
    default:
      return { kind: "problem", message: errorText(answer.status) };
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

/** The drafts of the person's ESPN leagues, from what the extension sent. Never throws. */
export function loadEspnDrafts(
  fetchFn: RewindFetch,
  baseUrl: string,
  token: string,
  timeoutMs = LIST_TIMEOUT_MS,
): Promise<LoadedDrafts> {
  return request<LoadedDrafts>(
    fetchFn,
    baseUrl,
    token,
    "/api/v1/rewind/espn/drafts",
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

/** The API's path for one draft, `after` added to it; `null` for an id that is not one. */
export function draftPath(draft: DraftRef, username: string, after = ""): string | null {
  if (!DRAFT_ID.test(draft.draftId)) return null;
  const id = encodeURIComponent(draft.draftId);
  if (draft.site === "espn") {
    return `/api/v1/rewind/espn/${id}/${encodeURIComponent(draft.season)}${after}`;
  }
  return `/api/v1/rewind/sleeper/${id}${after}?user=${encodeURIComponent(username.trim())}`;
}

/** One draft rewound for the person's team. Never throws. */
export function loadRewind(
  fetchFn: RewindFetch,
  baseUrl: string,
  token: string,
  draft: DraftRef,
  username: string,
  timeoutMs = REWIND_TIMEOUT_MS,
): Promise<LoadedRewind> {
  const path = draftPath(draft, username);
  if (path === null) {
    return Promise.resolve({ kind: "problem", message: "That isn't a draft id." });
  }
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
