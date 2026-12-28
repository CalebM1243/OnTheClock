/**
 * Talking to the keeper calculator (`POST /api/v1/keepers`, `GET /api/v1/keepers/players`)
 * and what the page remembers of the league's format. No browser globals here: the
 * page passes its own `fetch` and storage.
 */
import { readableDetail } from "../site/problem-words";
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import { BAD_ANSWER, NEEDS_HTTPS, errorText } from "../core/words";
import type { EveryoneOut, FoundPlayer, KeeperPlanOut, LeagueReadOut } from "../core/api.gen";
import { cleanSlots, ESPN_SLOTS, type Slots, usualStarters } from "../cheatsheet/settings";
import { allFlexOf, benchOf, hasKicker, lineupOf, type LeagueSetup } from "../site/league-setup";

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
  /** `connect`: Yahoo wants connecting (again), on the Account page. */
  | { readonly kind: "problem"; readonly message: string; readonly connect?: boolean };
export type Loaded<T> = { readonly kind: "ok"; readonly value: T } | Failure;

export const LOAD_TIMEOUT_MS = 40_000;
export const MAX_CANDIDATES = 16;

export interface Format {
  readonly teams: number;
  readonly lineup: "1qb" | "sf" | "2qb";
  readonly scoring: "ppr" | "half" | "std";
  readonly bench: number;
  readonly flex: number;
  /** Extra points per tight end catch and whether a kicker starts: only a league read
   * sets these (the form leaves them as read). */
  readonly tePremium: number;
  readonly kicker: boolean;
  readonly draftType: "snake" | "linear" | "auction";
  /** Your place in the first round (snake or linear); 0: not known. */
  readonly slot: number;
  /** A snake draft's reversal round (Sleeper's "third round reversal" is 3); 0: none. */
  readonly reversalRound: number;
  readonly budget: number;
  readonly maxKeepers: number;
  /** The league's lineup and bench, when its starters are not the usual ones. */
  readonly slots?: Slots;
  /** 6 when a passing touchdown pays that (else the usual 4). */
  readonly passTd?: 6;
}

export const DEFAULT_FORMAT: Format = {
  teams: 12,
  lineup: "1qb",
  scoring: "ppr",
  bench: 6,
  flex: 1,
  tePremium: 0,
  kicker: true,
  draftType: "snake",
  slot: 0,
  reversalRound: 0,
  budget: 200,
  maxKeepers: 3,
};

export interface Candidate {
  readonly playerId: string;
  readonly name: string;
  readonly position: string | null;
  readonly team: string | null;
  /** The round (snake, linear) or price (auction) as typed; "" until filled in. */
  readonly cost: string;
}

const UNEXPECTED = BAD_ANSWER;

function failure(status: number, sent: string, detail: string | null): Failure {
  switch (status) {
    case 401:
      return { kind: "needs-key", wrongKey: sent !== "" };
    case 404:
    case 409:
    case 422:
    case 502:
    case 503:
      return { kind: "problem", message: readableDetail(status, detail) ?? errorText(status) };
    case 424:
      return {
        kind: "problem",
        message: readableDetail(status, detail) ?? "Connect your Yahoo account again.",
        connect: true,
      };
    case 429:
      return { kind: "problem", message: "Too many tries from here. Wait a minute." };
    default:
      return { kind: "problem", message: errorText(status) };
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
  const got = await ask(
    fetchFn,
    baseUrl,
    token,
    path,
    body === undefined ? {} : { method: "POST", body: JSON.stringify(body) },
    LOAD_TIMEOUT_MS,
    async (answer, { secure, sent }): Promise<Loaded<T>> => {
      if (answer.status !== 200) {
        const failed = failure(answer.status, sent, await detailOf(answer));
        return failed.kind === "needs-key" && !secure
          ? { kind: "problem", message: NEEDS_HTTPS }
          : failed;
      }
      const value = await answer.json();
      return looks(value) ? { kind: "ok", value } : { kind: "problem", message: UNEXPECTED };
    },
  );
  return unanswered(got) ? noAnswerProblem(got) : got;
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
    flex: format.flex,
    tePremium: format.tePremium,
    kicker: format.kicker,
    draftType: format.draftType,
    maxKeepers: format.maxKeepers,
    ...(format.slots === undefined ? {} : { slots: format.slots }),
    ...(format.passTd === undefined ? {} : { passTd: format.passTd }),
  };
  const auction = format.draftType === "auction";
  if (!auction && format.slot > 0) league.slot = format.slot;
  if (format.draftType === "snake" && format.reversalRound > 0) {
    league.reversalRound = format.reversalRound;
  }
  if (auction) league.budget = format.budget;
  return {
    league,
    candidates: candidates.map((c, n) => ({
      playerId: c.playerId,
      [auction ? "price" : "round"]: costs[n],
    })),
  };
}

/** Why "Compare" is off: the players with no usable cost, named (up to three). `null`
 * when the list is empty (the caller says that) or every cost is set. */
export function costProblem(format: Format, candidates: readonly Candidate[]): string | null {
  const bad = candidates.filter((c) => parseCost(c.cost, format.draftType) === null);
  if (bad.length === 0) return null;
  const names = bad.slice(0, 3).map((c) => c.name);
  const more = bad.length > 3 ? ` and ${bad.length - 3} more` : "";
  const what = format.draftType === "auction" ? "a price in dollars" : "a round (1 to 40)";
  const count = bad.length === 1 ? "1 player still needs" : `${bad.length} players still need`;
  return `${count} ${what}: ${names.join(", ")}${more}.`;
}

export function parseCost(text: string, draftType: Format["draftType"]): number | null {
  if (!/^\d{1,4}$/.test(text.trim())) return null;
  const value = Number(text);
  if (draftType !== "auction") return value >= 1 && value <= 40 ? value : null;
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

/** A Sleeper league id from what was typed: the id itself or a link with it. */
export function leagueIdFrom(text: string): string | null {
  const found = /(?:^|\/leagues?\/)(\d{6,24})(?:\/|$|\?)/.exec(text.trim());
  if (found !== null) return found[1] ?? null;
  return /^\d{6,24}$/.test(text.trim()) ? text.trim() : null;
}

/** Your Sleeper keeper league's format, players and their costs (last season's round,
 * less `roundsEarlier`; last season's price in an auction). */
export function readLeague(
  fetchFn: KeepersFetch,
  baseUrl: string,
  token: string,
  leagueId: string,
  user: string,
  roundsEarlier: number,
): Promise<Loaded<LeagueReadOut>> {
  const query = new URLSearchParams({ user: user.trim(), roundsEarlier: String(roundsEarlier) });
  const path = `/api/v1/keepers/sleeper/${encodeURIComponent(leagueId)}?${query.toString()}`;
  return call(fetchFn, baseUrl, token, path, undefined, looksLikeRead);
}

/** Your Yahoo team's players, read with your own Yahoo connection. Yahoo doesn't say what
 * a keeper costs, so every cost comes back empty. */
export function readYahooKeepers(
  fetchFn: KeepersFetch,
  baseUrl: string,
  token: string,
  leagueId: string,
): Promise<Loaded<LeagueReadOut>> {
  const path = `/api/v1/yahoo/leagues/${encodeURIComponent(leagueId)}/keepers`;
  return call(fetchFn, baseUrl, token, path, undefined, looksLikeRead);
}

export function looksLikeRead(body: unknown): body is LeagueReadOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return typeof value.league === "object" && value.league !== null && Array.isArray(value.players);
}

/** The players a league read gives: the ones with a projection, the most projected
 * first, each with the cost read ("" where none was). */
export function candidatesFromRead(read: LeagueReadOut): Candidate[] {
  const auction = read.league.draftType === "auction";
  return read.players
    .filter((p) => p.name !== null)
    .slice(0, MAX_CANDIDATES)
    .map((p) => {
      const cost = auction ? p.price : p.round;
      return {
        playerId: p.playerId,
        name: p.name ?? p.playerId,
        position: p.position,
        team: p.team,
        cost: cost === null ? "" : String(cost),
      };
    });
}

/** A keeper the draft panel's link names (`k=cost|name` or `k=cost|name|sleeperId`). */
export interface LinkedKeeper {
  readonly cost: string;
  readonly name: string;
  readonly playerId: string | null;
}

export function keepersFromLink(search: string): LinkedKeeper[] {
  const out: LinkedKeeper[] = [];
  for (const value of new URLSearchParams(search).getAll("k").slice(0, MAX_CANDIDATES)) {
    const [cost = "", name = "", id = ""] = value.split("|");
    if (!/^\d{1,4}$/.test(cost) || name.trim().length < 2 || name.length > 60) continue;
    out.push({ cost, name: name.trim(), playerId: /^\d{1,12}$/.test(id) ? id : null });
  }
  return out;
}

/** The linked keepers as candidates: a Sleeper id is used as it is, a name is looked
 * up (the player whose name matches, ignoring case; else the first found). */
export async function resolveLinked(
  linked: readonly LinkedKeeper[],
  find: (name: string) => Promise<Loaded<readonly FoundPlayer[]>>,
): Promise<Candidate[]> {
  const out: Candidate[] = [];
  for (const k of linked) {
    if (k.playerId !== null) {
      out.push({ playerId: k.playerId, name: k.name, position: null, team: null, cost: k.cost });
      continue;
    }
    const found = await find(k.name);
    if (found.kind !== "ok" || found.value.length === 0) continue;
    const want = k.name.toLowerCase();
    const best = found.value.find((p) => p.name.toLowerCase() === want) ?? found.value[0];
    if (best !== undefined) out.push({ ...best, cost: k.cost });
  }
  return out;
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

/** The key the old keeper page kept its whole format in (read once, for what is kept). */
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
  const format: Format = {
    teams: within(v.teams, 2, 20, d.teams),
    lineup: LINEUPS.find((l) => l === v.lineup) ?? d.lineup,
    scoring: SCORINGS.find((s) => s === v.scoring) ?? d.scoring,
    bench: within(v.bench, 0, 30, d.bench),
    flex: within(v.flex, 0, 3, d.flex),
    tePremium:
      typeof v.tePremium === "number" && v.tePremium >= 0 && v.tePremium <= 2
        ? v.tePremium
        : d.tePremium,
    kicker: typeof v.kicker === "boolean" ? v.kicker : d.kicker,
    draftType: v.draftType === "auction" || v.draftType === "linear" ? v.draftType : "snake",
    slot: within(v.slot, 0, 20, d.slot),
    reversalRound: within(v.reversalRound, 0, 40, d.reversalRound),
    budget: within(v.budget, 1, 1000, d.budget),
    maxKeepers: within(v.maxKeepers, 1, 6, d.maxKeepers),
  };
  const slots = typeof v.slots === "object" ? cleanSlots(v.slots) : ESPN_SLOTS;
  // `cleanSlots` answers ESPN's lineup itself (the same object) for one that is none.
  const own = slots !== ESPN_SLOTS && !usualStarters(slots, format);
  return {
    ...format,
    ...(own ? { slots } : {}),
    ...(v.passTd === 6 ? { passTd: 6 as const } : {}),
  };
}

// What only the keeper page asks (the rest is "Your league", shared by the draft prep pages).

export interface KeeperExtras {
  /** The most keepers a team may keep. */
  readonly maxKeepers: number;
  /** A snake draft's reversal round; 0: none. */
  readonly reversalRound: number;
  /** The same order every round, not a snake. */
  readonly linear: boolean;
}

export const DEFAULT_EXTRAS: KeeperExtras = { maxKeepers: 3, reversalRound: 0, linear: false };

const EXTRAS_KEY = "ontheclock.keepers.extras.v1";

function extrasFrom(raw: unknown): Partial<KeeperExtras> {
  if (typeof raw !== "object" || raw === null) return {};
  const v = raw as Record<string, unknown>;
  const out: { -readonly [K in keyof KeeperExtras]?: KeeperExtras[K] } = {};
  if (typeof v.maxKeepers === "number") out.maxKeepers = within(v.maxKeepers, 1, 6, 3);
  if (typeof v.reversalRound === "number") out.reversalRound = within(v.reversalRound, 0, 40, 0);
  if (typeof v.linear === "boolean") out.linear = v.linear;
  else if (v.draftType === "linear") out.linear = true;
  return out;
}

function stored(store: { getItem(key: string): string | null }, key: string): unknown {
  try {
    return JSON.parse(store.getItem(key) ?? "null");
  } catch {
    return null;
  }
}

/** The saved extras, else what the old keeper page saved, else the defaults. */
export function loadExtras(store: { getItem(key: string): string | null }): KeeperExtras {
  return {
    ...DEFAULT_EXTRAS,
    ...extrasFrom(stored(store, FORMAT_KEY)),
    ...extrasFrom(stored(store, EXTRAS_KEY)),
  };
}

export function saveExtras(
  store: { setItem(k: string, v: string): void },
  extras: KeeperExtras,
): void {
  try {
    store.setItem(EXTRAS_KEY, JSON.stringify(extras));
  } catch {
    // Storage that is blocked: the choice lasts until the page closes.
  }
}

/** The format the calculator is asked about: "Your league" and the keeper-only choices. */
export function formatFromSetup(setup: LeagueSetup, extras: KeeperExtras): Format {
  const auction = setup.auction;
  return formatFrom({
    teams: setup.teams,
    lineup: lineupOf(setup.slots),
    scoring: setup.scoring,
    bench: benchOf(setup.slots),
    flex: allFlexOf(setup.slots),
    tePremium: setup.tePremium,
    kicker: hasKicker(setup.slots),
    draftType: auction ? "auction" : extras.linear ? "linear" : "snake",
    slot: setup.slot,
    reversalRound: auction || extras.linear ? 0 : extras.reversalRound,
    budget: setup.budget,
    maxKeepers: extras.maxKeepers,
    slots: setup.slots,
    passTd: setup.passTd,
  });
}

/** Whether a link names any part of the format. */
export function linkNamesFormat(search: string): boolean {
  const q = new URLSearchParams(search);
  return ["teams", "bench", "slot", "rr", "budget", "lineup", "scoring", "type"].some((n) =>
    q.has(n),
  );
}

/** The format a link names (`?teams=10&lineup=sf&type=snake&slot=3&rr=3...`) on top of
 * `base`: the draft panel links here with the draft's own settings. */
export function formatFromLink(search: string, base: Format): Format {
  const q = new URLSearchParams(search);
  const num = (name: string): number | undefined => {
    const text = q.get(name);
    return text !== null && /^\d{1,4}$/.test(text) ? Number(text) : undefined;
  };
  // A link's settings are that draft's own: its lineup is the one the link names, not
  // "Your league"'s spots.
  const { slots: _slots, passTd: _passTd, ...rest } = base;
  return formatFrom({
    ...rest,
    teams: num("teams") ?? base.teams,
    bench: num("bench") ?? base.bench,
    slot: num("slot") ?? base.slot,
    reversalRound: num("rr") ?? (q.has("type") ? 0 : base.reversalRound),
    budget: num("budget") ?? base.budget,
    lineup: q.get("lineup") ?? base.lineup,
    scoring: q.get("scoring") ?? base.scoring,
    draftType: q.get("type") ?? base.draftType,
  });
}

/** Whom each team will probably keep (GET /api/v1/keepers/sleeper/{id}/everyone). */
export async function loadEveryone(
  fetchFn: KeepersFetch,
  baseUrl: string,
  token: string,
  leagueId: string,
  user: string,
  roundsEarlier: number,
  maxKeepers: number | null,
): Promise<Loaded<EveryoneOut>> {
  const query = new URLSearchParams({ user, roundsEarlier: String(roundsEarlier) });
  if (maxKeepers !== null) query.set("maxKeepers", String(maxKeepers));
  const id = encodeURIComponent(leagueId);
  const path = `/api/v1/keepers/sleeper/${id}/everyone?${query}`;
  return call(fetchFn, baseUrl, token, path, undefined, looksLikeEveryone);
}

/** The same for an ESPN league (GET /api/v1/keepers/espn/{id}/everyone). */
export function loadEspnEveryone(
  fetchFn: KeepersFetch,
  baseUrl: string,
  token: string,
  leagueId: string,
  roundsEarlier: number,
  maxKeepers: number | null,
): Promise<Loaded<EveryoneOut>> {
  const query = new URLSearchParams({ roundsEarlier: String(roundsEarlier) });
  if (maxKeepers !== null) query.set("maxKeepers", String(maxKeepers));
  const id = encodeURIComponent(leagueId);
  const path = `/api/v1/keepers/espn/${id}/everyone?${query}`;
  return call(fetchFn, baseUrl, token, path, undefined, looksLikeEveryone);
}

function looksLikeEveryone(body: unknown): body is EveryoneOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return Array.isArray(value.teams) && Array.isArray(value.back);
}
