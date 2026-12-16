/**
 * Talking to the keeper calculator (`POST /api/v1/keepers`, `GET /api/v1/keepers/players`)
 * and what the page remembers of the league's format. No browser globals here: the
 * page passes its own `fetch` and storage.
 */
import type { FoundPlayer, KeeperPlanOut } from "../core/api.gen";
import { checkServerUrl } from "../core/server-url";
import { NEEDS_HTTPS } from "../stats/load";

export type KeepersFetch = (
  url: string,
  init: {
    method?: string;
    headers: Record<string, string>;
    body?: string;
    signal?: AbortSignal;
    credentials?: "same-origin";
  },
) => Promise<{ status: number; json(): Promise<unknown> }>;

export type Failure =
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };
export type Loaded<T> = { readonly kind: "ok"; readonly value: T } | Failure;

export const LOAD_TIMEOUT_MS = 40_000;
export const MAX_CANDIDATES = 16;

export interface Format {
  readonly teams: number;
  readonly lineup: "1qb" | "sf" | "2qb";
  readonly scoring: "ppr" | "half" | "std";
  readonly bench: number;
  readonly draftType: "snake" | "auction";
  /** Your place in the first round (snake); 0: not known. */
  readonly slot: number;
  readonly budget: number;
  readonly maxKeepers: number;
}

export const DEFAULT_FORMAT: Format = {
  teams: 12,
  lineup: "1qb",
  scoring: "ppr",
  bench: 6,
  draftType: "snake",
  slot: 0,
  budget: 200,
  maxKeepers: 3,
};

export interface Candidate {
  readonly playerId: string;
  readonly name: string;
  readonly position: string | null;
  readonly team: string | null;
  /** The round (snake) or price (auction) as typed; "" until filled in. */
  readonly cost: string;
}

const UNEXPECTED = "The server's answer wasn't what this page expects.";

function failure(status: number, sent: string, detail: string | null): Failure {
  switch (status) {
    case 401:
      return { kind: "needs-key", wrongKey: sent !== "" };
    case 409:
    case 422:
    case 503:
      return { kind: "problem", message: detail ?? `The server answered ${status}.` };
    case 429:
      return { kind: "problem", message: "Too many tries from here. Wait a minute." };
    default:
      return { kind: "problem", message: `The server answered ${status}. Try again soon.` };
  }
}

async function detailOf(answer: { json(): Promise<unknown> }): Promise<string | null> {
  try {
    const body = (await answer.json()) as { detail?: unknown };
    return typeof body.detail === "string" ? body.detail.slice(0, 300) : null;
  } catch {
    return null;
  }
}

async function call<T>(
  fetchFn: KeepersFetch,
  baseUrl: string,
  token: string,
  path: string,
  body: unknown,
  looks: (value: unknown) => value is T,
): Promise<Loaded<T>> {
  const secure = checkServerUrl(baseUrl).ok;
  const headers: Record<string, string> = { Accept: "application/json" };
  if (token !== "" && secure) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), LOAD_TIMEOUT_MS);
  try {
    const init = { headers, signal: controller.signal, credentials: "same-origin" as const };
    const answer = await fetchFn(
      `${baseUrl}${path}`,
      body === undefined ? init : { ...init, method: "POST", body: JSON.stringify(body) },
    );
    if (answer.status !== 200) {
      const failed = failure(answer.status, secure ? token : "", await detailOf(answer));
      return failed.kind === "needs-key" && !secure
        ? { kind: "problem", message: NEEDS_HTTPS }
        : failed;
    }
    const value = await answer.json();
    return looks(value) ? { kind: "ok", value } : { kind: "problem", message: UNEXPECTED };
  } catch {
    return { kind: "problem", message: "Couldn't reach the server. Try again in a moment." };
  } finally {
    clearTimeout(timer);
  }
}

/** The league format and candidates as the server's request. A snake candidate costs a
 * round, an auction one a price: `null` when one has no valid cost. */
export function requestBody(format: Format, candidates: readonly Candidate[]): object | null {
  const costs = candidates.map((c) => parseCost(c.cost, format.draftType));
  if (candidates.length === 0 || costs.some((cost) => cost === null)) return null;
  const league: Record<string, unknown> = {
    teams: format.teams,
    lineup: format.lineup,
    scoring: format.scoring,
    bench: format.bench,
    draftType: format.draftType,
    maxKeepers: format.maxKeepers,
  };
  if (format.draftType === "snake" && format.slot > 0) league.slot = format.slot;
  if (format.draftType === "auction") league.budget = format.budget;
  return {
    league,
    candidates: candidates.map((c, n) => ({
      playerId: c.playerId,
      [format.draftType === "snake" ? "round" : "price"]: costs[n],
    })),
  };
}

export function parseCost(text: string, draftType: Format["draftType"]): number | null {
  if (!/^\d{1,4}$/.test(text.trim())) return null;
  const value = Number(text);
  if (draftType === "snake") return value >= 1 && value <= 40 ? value : null;
  return value <= 1000 ? value : null;
}

export function loadPlan(
  fetchFn: KeepersFetch,
  baseUrl: string,
  token: string,
  body: object,
): Promise<Loaded<KeeperPlanOut>> {
  return call(fetchFn, baseUrl, token, "/api/v1/keepers", body, looksLikePlan);
}

export function findPlayers(
  fetchFn: KeepersFetch,
  baseUrl: string,
  token: string,
  query: string,
): Promise<Loaded<readonly FoundPlayer[]>> {
  const path = `/api/v1/keepers/players?q=${encodeURIComponent(query.trim())}`;
  return call(fetchFn, baseUrl, token, path, undefined, looksLikePlayers);
}

export function looksLikePlan(body: unknown): body is KeeperPlanOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    Array.isArray(value.options) &&
    typeof value.best === "object" &&
    value.best !== null &&
    typeof value.unit === "string"
  );
}

export function looksLikePlayers(body: unknown): body is readonly FoundPlayer[] {
  return (
    Array.isArray(body) &&
    body.every(
      (p: unknown) =>
        typeof p === "object" &&
        p !== null &&
        typeof (p as { playerId?: unknown }).playerId === "string",
    )
  );
}

// ---------------------------------------------------------------- what is remembered

const FORMAT_KEY = "ontheclock.keepers.format.v1";
const LINEUPS = ["1qb", "sf", "2qb"] as const;
const SCORINGS = ["ppr", "half", "std"] as const;

function within(value: unknown, low: number, high: number, fallback: number): number {
  return typeof value === "number" && Number.isInteger(value) && value >= low && value <= high
    ? value
    : fallback;
}

/** A format from stored or linked values: anything out of range falls back to the default. */
export function formatFrom(raw: unknown): Format {
  const d = DEFAULT_FORMAT;
  if (typeof raw !== "object" || raw === null) return d;
  const v = raw as Record<string, unknown>;
  return {
    teams: within(v.teams, 2, 20, d.teams),
    lineup: LINEUPS.find((l) => l === v.lineup) ?? d.lineup,
    scoring: SCORINGS.find((s) => s === v.scoring) ?? d.scoring,
    bench: within(v.bench, 0, 30, d.bench),
    draftType: v.draftType === "auction" ? "auction" : "snake",
    slot: within(v.slot, 0, 20, d.slot),
    budget: within(v.budget, 1, 1000, d.budget),
    maxKeepers: within(v.maxKeepers, 1, 6, d.maxKeepers),
  };
}

export function loadFormat(store: { getItem(key: string): string | null }): Format {
  try {
    return formatFrom(JSON.parse(store.getItem(FORMAT_KEY) ?? "null"));
  } catch {
    return DEFAULT_FORMAT;
  }
}

export function saveFormat(store: { setItem(k: string, v: string): void }, format: Format): void {
  store.setItem(FORMAT_KEY, JSON.stringify(format));
}

/** The format a link names (`?teams=10&lineup=sf&type=auction&slot=3...`) on top of
 * `base`: the draft panel links here with the draft's own settings. */
export function formatFromLink(search: string, base: Format): Format {
  const q = new URLSearchParams(search);
  const num = (name: string): number | undefined => {
    const text = q.get(name);
    return text !== null && /^\d{1,4}$/.test(text) ? Number(text) : undefined;
  };
  return formatFrom({
    ...base,
    teams: num("teams") ?? base.teams,
    bench: num("bench") ?? base.bench,
    slot: num("slot") ?? base.slot,
    budget: num("budget") ?? base.budget,
    lineup: q.get("lineup") ?? base.lineup,
    scoring: q.get("scoring") ?? base.scoring,
    draftType: q.get("type") ?? base.draftType,
  });
}
