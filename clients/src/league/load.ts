/**
 * Fetching a league's waiver advice
 * (`GET /api/v1/sleeper/leagues/{league}/waivers?user=`) and what each answer means
 * for the page. No browser globals here: the page passes its own `fetch`.
 */
import type { WaiverAdvice } from "../core/api.gen";
import { checkServerUrl } from "../core/server-url";
import { NEEDS_HTTPS } from "../stats/load";

export type LeagueFetch = (
  url: string,
  init: { headers: Record<string, string>; signal?: AbortSignal; credentials?: "same-origin" },
) => Promise<{ status: number; json(): Promise<unknown> }>;

export type Loaded =
  | { readonly kind: "ok"; readonly advice: WaiverAdvice }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

export const LOAD_TIMEOUT_MS = 30_000;
const LEAGUE_ID = /^\d{6,25}$/;
const LEAGUE_IN_LINK = /\/leagues\/(\d{6,25})(?:[/?#]|$)/;
const USERNAME = /^[A-Za-z0-9_]{1,40}$/;

/** A Sleeper league id from a league link or the bare number; `null` otherwise. */
export function leagueIdFromInput(input: string): string | null {
  const text = input.trim();
  if (LEAGUE_ID.test(text)) return text;
  return LEAGUE_IN_LINK.exec(text)?.[1] ?? null;
}

export function validUsername(input: string): boolean {
  return USERNAME.test(input.trim());
}

/** Never throws; gives up after `timeoutMs`. */
export async function loadAdvice(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  leagueId: string,
  username: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<Loaded> {
  const secure = checkServerUrl(baseUrl).ok;
  const headers: Record<string, string> = { Accept: "application/json" };
  if (token !== "" && secure) headers.Authorization = `Bearer ${token}`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const url =
    `${baseUrl}/api/v1/sleeper/leagues/${encodeURIComponent(leagueId)}/waivers` +
    `?user=${encodeURIComponent(username.trim())}`;
  try {
    const answer = await fetchFn(url, {
      headers,
      signal: controller.signal,
      credentials: "same-origin",
    });
    const loaded = await readAnswer(answer, secure ? token : "");
    return loaded.kind === "needs-key" && !secure
      ? { kind: "problem", message: NEEDS_HTTPS }
      : loaded;
  } catch {
    return { kind: "problem", message: "Couldn't reach the server. Try again in a moment." };
  } finally {
    clearTimeout(timer);
  }
}

async function readAnswer(
  answer: { status: number; json(): Promise<unknown> },
  token: string,
): Promise<Loaded> {
  switch (answer.status) {
    case 200: {
      const body = await answer.json();
      return looksLikeAdvice(body)
        ? { kind: "ok", advice: body }
        : { kind: "problem", message: "The server's answer wasn't what this page expects." };
    }
    case 401:
      return { kind: "needs-key", wrongKey: token !== "" };
    case 404:
      return { kind: "problem", message: "That league, or your team in it, wasn't found." };
    case 409:
      return { kind: "problem", message: "Waiver advice is for leagues in the regular season." };
    case 429:
      return { kind: "problem", message: "Too many tries from here. Wait a minute." };
    default:
      return { kind: "problem", message: `The server answered ${answer.status}. Try again soon.` };
  }
}

export function looksLikeAdvice(body: unknown): body is WaiverAdvice {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    typeof value.week === "number" &&
    Array.isArray(value.roster) &&
    Array.isArray(value.moves) &&
    Array.isArray(value.starters) &&
    Array.isArray(value.trending)
  );
}

/** "12 min old", "3 h old", or "" when unknown. `now` in ms. */
export function ageText(when: string | null, now: number): string {
  if (when === null) return "";
  const at = Date.parse(when);
  if (Number.isNaN(at)) return "";
  const minutes = Math.max(0, Math.round((now - at) / 60_000));
  if (minutes < 60) return `${minutes} min old`;
  return `${Math.round(minutes / 60)} h old`;
}

/** The league and Sleeper username this browser used last. Its own storage key, apart
 * from the dashboard's settings, and only values that pass the same checks as typed. */
export interface LeagueChoice {
  readonly leagueId: string;
  readonly username: string;
}

const CHOICE_KEY = "ontheclock.league.v1";

export function loadChoice(store: { getItem(key: string): string | null }): LeagueChoice | null {
  let raw: unknown;
  try {
    raw = JSON.parse(store.getItem(CHOICE_KEY) ?? "null");
  } catch {
    return null;
  }
  if (typeof raw !== "object" || raw === null) return null;
  const value = raw as Record<string, unknown>;
  if (typeof value.leagueId !== "string" || typeof value.username !== "string") return null;
  const leagueId = leagueIdFromInput(value.leagueId);
  if (leagueId !== value.leagueId || !validUsername(value.username)) return null;
  return { leagueId, username: value.username };
}

export function saveChoice(
  store: { setItem(key: string, value: string): void },
  choice: LeagueChoice,
): void {
  store.setItem(CHOICE_KEY, JSON.stringify(choice));
}
