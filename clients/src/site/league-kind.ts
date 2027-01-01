/**
 * Whether a Sleeper league keeps players, as far as this browser has been told (issue #1451).
 * The League page reads it with the league's state and leaves it here; Keepers and Prep's row
 * of links use it without asking the server again. Kept small and free of other modules: every
 * page's header reads it.
 */
const KINDS_KEY = "ontheclock.league.kind.v1";
const ANYWAY_KEY = "ontheclock.keepers.anyway.v1";
const DONE_KEY = "ontheclock.keepers.done.v1";
const KEEP = 20;
const ID = /^(espn:)?\d{1,25}$/;

export type Kind = "redraft" | "keeper" | "dynasty" | "guillotine";

interface Store {
  getItem(key: string): string | null;
  setItem?(key: string, value: string): void;
}

function json(store: Store, key: string): unknown {
  try {
    return JSON.parse(store.getItem(key) ?? "null");
  } catch {
    return null;
  }
}

function write(store: Store, key: string, value: unknown): void {
  try {
    store.setItem?.(key, JSON.stringify(value));
  } catch {
    // Nowhere to keep it: pages behave as if it was never known.
  }
}

function kinds(store: Store): Record<string, unknown> {
  const all = json(store, KINDS_KEY);
  return typeof all === "object" && all !== null ? (all as Record<string, unknown>) : {};
}

/** An ESPN league's place in what is remembered: its numbers are not Sleeper's. */
export const espnKindKey = (leagueId: string): string => `espn:${leagueId}`;

/** Keeps what Sleeper or ESPN said of a league (the newest 20 leagues). */
export function rememberKind(store: Store, leagueId: string, kind: Kind): void {
  if (!ID.test(leagueId)) return;
  const rest = Object.entries(kinds(store)).filter(([id]) => id !== leagueId);
  write(store, KINDS_KEY, Object.fromEntries([...rest, [leagueId, kind]].slice(-KEEP)));
}

/** Where a chosen league's kind and keepers are kept: Sleeper and ESPN ones only. */
export function kindKeyOf(source: { readonly kind: string; readonly id?: string }): string | null {
  if (source.id === undefined) return null;
  if (source.kind === "sleeper") return source.id;
  return source.kind === "espn" ? espnKindKey(source.id) : null;
}

/** What a list of Sleeper leagues says of one by its name ("best ball dynasty"): nothing for
 * a league it names no keeping for. */
export function rememberFormat(store: Store, leagueId: string, formatName: string): void {
  if (formatName.includes("dynasty")) rememberKind(store, leagueId, "dynasty");
  else if (formatName === "keeper") rememberKind(store, leagueId, "keeper");
}

/** What is known of a keeper league's keepers: how many its own site lists as kept, and when
 * they were last worked out here. */
export interface KeepersDone {
  readonly kept?: number;
  readonly at?: number;
}

function doneList(store: Store): Partial<Record<string, KeepersDone>> {
  const all = json(store, DONE_KEY);
  return typeof all === "object" && all !== null ? all : {};
}

const count = (v: unknown): number | undefined =>
  typeof v === "number" && Number.isFinite(v) && v > 0 ? v : undefined;

export function keepersDone(store: Store, key: string): KeepersDone {
  const one = doneList(store)[key];
  const kept = count(one?.kept);
  const at = count(one?.at);
  return { ...(kept === undefined ? {} : { kept }), ...(at === undefined ? {} : { at }) };
}

function keepDone(store: Store, key: string, one: KeepersDone): void {
  if (!ID.test(key)) return;
  const rest = Object.entries(doneList(store)).filter(([id]) => id !== key);
  write(store, DONE_KEY, Object.fromEntries([...rest, [key, one]].slice(-KEEP)));
}

/** What the league's own answer lists as kept; none (or not set yet) clears it. */
export function rememberKept(store: Store, key: string, kept: number): void {
  const { at } = keepersDone(store, key);
  if (kept === 0 && keepersDone(store, key).kept === undefined) return;
  keepDone(store, key, { ...(at === undefined ? {} : { at }), ...(kept > 0 ? { kept } : {}) });
}

/** Keepers were worked out for this league in this browser. */
export function rememberWorkedOut(store: Store, key: string, at: number): void {
  keepDone(store, key, { ...keepersDone(store, key), at });
}

/** The kind remembered of a chosen league; `undefined`: not known. */
export function kindOfSource(
  store: Store,
  source: { readonly kind: string; readonly id?: string },
): Kind | undefined {
  const key = kindKeyOf(source);
  const kind = key === null ? undefined : kinds(store)[key];
  return kind === "redraft" || kind === "keeper" || kind === "dynasty" || kind === "guillotine"
    ? kind
    : undefined;
}

/** What one read of a league said of its keeping, under its key ({@link kindKeyOf}). */
export function rememberRead(
  store: Store,
  key: string,
  read: { readonly leagueKind?: Kind | null | undefined; readonly kept?: number | undefined },
): void {
  if (!read.leagueKind) return;
  rememberKind(store, key, read.leagueKind);
  if (read.leagueKind === "keeper") rememberKept(store, key, read.kept ?? 0);
}

/** True only for a league Sleeper calls a dynasty one. */
export function isDynasty(store: Store, leagueId: string | null | undefined): boolean {
  return typeof leagueId === "string" && kinds(store)[leagueId] === "dynasty";
}

/** True for a league known to keep players from year to year: a keeper or dynasty one. */
export function keepsPlayers(store: Store, leagueId: string): boolean {
  const kind = kinds(store)[leagueId];
  return kind === "keeper" || kind === "dynasty";
}

/** Whether what kind of league this is has been told. */
export function kindKnown(store: Store, leagueId: string): boolean {
  return kinds(store)[leagueId] !== undefined;
}

/** {@link isDynasty} for the league that "Your league" is filled in from. */
export function sourceIsDynasty(
  store: Store,
  source: { readonly kind: string; readonly id?: string },
): boolean {
  return source.kind === "sleeper" && isDynasty(store, source.id);
}

/** The kind in a league's format answer, when it names one we know. */
export function kindIn(body: unknown): Kind | null {
  const kind = (body as { leagueKind?: unknown } | null)?.leagueKind;
  return kind === "redraft" || kind === "keeper" || kind === "dynasty" || kind === "guillotine"
    ? kind
    : null;
}

/** True only for a league called a redraft or guillotine one: nobody is carried over. */
export function startsFresh(store: Store, leagueId: string): boolean {
  const kind = kinds(store)[leagueId];
  return kind === "redraft" || kind === "guillotine";
}

function anywayList(store: Store): string[] {
  const list = json(store, ANYWAY_KEY);
  return Array.isArray(list) ? list.filter((id): id is string => typeof id === "string") : [];
}

/** The person asked for the keeper page for this league all the same (a house rule). */
export function saidAnyway(store: Store, leagueId: string): boolean {
  return anywayList(store).includes(leagueId);
}

export function rememberAnyway(store: Store, leagueId: string): void {
  const rest = anywayList(store).filter((id) => id !== leagueId);
  write(store, ANYWAY_KEY, [...rest, leagueId].slice(-KEEP));
}

/** The league the pages are about ("Your league", else the League page's choice), as its
 * kind is remembered. */
function currentKindKey(store: Store): string | null {
  const source = (json(store, "ontheclock.setup.v1") as { source?: unknown } | null)?.source;
  const named = source as { kind?: unknown; id?: unknown } | undefined;
  if (named?.kind === "sleeper" || named?.kind === "espn") {
    if (typeof named.id !== "string") return null;
    return named.kind === "espn" ? espnKindKey(named.id) : named.id;
  }
  if (store.getItem("ontheclock.league.platform.v1") === "espn") {
    const espn = store.getItem("ontheclock.league.espn.v1");
    return espn === null ? null : espnKindKey(espn);
  }
  const choice = json(store, "ontheclock.league.v1") as { leagueId?: unknown } | null;
  return typeof choice?.leagueId === "string" ? choice.leagueId : null;
}

/** Where the Keepers page's advice and the practice page's typed keepers are saved, each
 * by `sleeper:<id>` or `espn:<id>` (site/keepers-mine.ts, practice/kept-typed.ts). */
const TYPED_KEYS = ["ontheclock.keepers.mine.v1", "ontheclock.practice.kept.v1"];

function typedBefore(store: Store, key: string): boolean {
  const saved = key.startsWith("espn:") ? key : `sleeper:${key}`;
  return TYPED_KEYS.some((at) => {
    const all = json(store, at);
    return typeof all === "object" && all !== null && saved in all;
  });
}

/** Whether Prep leaves Keepers out: its league keeps nobody, none were typed for it and the
 * person never asked for the page all the same. Not known counts as shown. */
export function keepersHidden(store: Store): boolean {
  try {
    const id = currentKindKey(store);
    if (id === null || !startsFresh(store, id)) return false;
    return !typedBefore(store, id) && !saidAnyway(store, id);
  } catch {
    return false; // Blocked storage: nothing is known.
  }
}
