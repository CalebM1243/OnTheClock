/**
 * A small record of the person's own finished draft, kept on this device (issue #1446), so
 * the Draft page can still show the grade and the picks once the live report is closed. The
 * grade is kept as it was given and never worked out again. One record per league, under
 * 3 kB each; signing out drops them with the saved league (site/saved-league.ts). Website
 * only. Storage that is blocked, full or odd means there is no record, never an error.
 * draft-record.ts makes one from a live draft.
 */
import type { LeftRow } from "../core/left-over";
import type { GradeTone } from "../core/report-view";
import type { TextStore } from "./remembered";

export const DRAFT_RECORD_KEY = "ontheclock.draft-record.v1";
/** Leagues kept; the newest last. */
export const RECORDS_KEPT = 4;
/** The most one record may take, in characters of JSON. */
export const RECORD_MOST = 3_000;

export interface RecordPick {
  /** "1.03", an auction's "$34", or "Kept" for a keeper with no pick. */
  readonly at: string;
  readonly id: string;
  readonly name: string;
  readonly pos: string | null;
  readonly team: string | null;
}

export interface DraftRecord {
  /** `sleeper:123` or `espn:456`. */
  readonly league: string;
  readonly season: string;
  /** Whose: {@link whoKey} of the signed-in email, "" without one. */
  readonly who: string;
  readonly draftId: string;
  readonly grade: string;
  readonly tone: GradeTone;
  /** The team's place in the report's power ranking. */
  readonly place: number;
  readonly teams: number;
  /** What was unusual about the report's numbers, as it said it. */
  readonly notes: readonly string[];
  readonly picks: readonly RecordPick[];
  /** The best players nobody took, ten at most; absent in an older record. */
  readonly left?: readonly LeftRow[];
  /** When it was first kept (epoch ms); absent in an older record. */
  readonly at?: number;
}

/** An account as the record names it: not the email itself. */
export function whoKey(email: string | null | undefined): string {
  if (!email) return "";
  let hash = 0x811c9dc5;
  for (const letter of email.toLowerCase()) {
    hash = Math.imul(hash ^ (letter.codePointAt(0) ?? 0), 0x01000193) >>> 0;
  }
  return hash.toString(16);
}

const text = (value: unknown, most: number): value is string =>
  typeof value === "string" && value.length <= most;
const count = (value: unknown): value is number =>
  Number.isInteger(value) && (value as number) >= 1 && (value as number) <= 64;
const orNull = (value: unknown, most: number): boolean => value === null || text(value, most);

function isPick(value: unknown): value is RecordPick {
  if (typeof value !== "object" || value === null) return false;
  const pick = value as Record<string, unknown>;
  return (
    text(pick.at, 8) &&
    text(pick.id, 40) &&
    text(pick.name, 60) &&
    orNull(pick.pos, 8) &&
    orNull(pick.team, 4)
  );
}

function isLeft(value: unknown): value is LeftRow {
  if (typeof value !== "object" || value === null) return false;
  const row = value as Record<string, unknown>;
  return (
    text(row.id, 64) &&
    text(row.name, 60) &&
    text(row.position, 8) &&
    orNull(row.team, 4) &&
    text(row.points, 12) &&
    orNull(row.injury, 40) &&
    orNull(row.line, 60)
  );
}

const leftOk = (left: unknown): boolean =>
  left === undefined || (Array.isArray(left) && left.every(isLeft));

function isRecord(value: unknown): value is DraftRecord {
  if (typeof value !== "object" || value === null) return false;
  const r = value as Record<string, unknown>;
  return (
    text(r.league, 40) &&
    text(r.season, 8) &&
    text(r.who, 8) &&
    text(r.draftId, 80) &&
    text(r.grade, 3) &&
    ["a", "b", "c", "d"].includes(r.tone as string) &&
    count(r.place) &&
    count(r.teams) &&
    Array.isArray(r.notes) &&
    r.notes.every((note) => text(note, 400)) &&
    Array.isArray(r.picks) &&
    r.picks.every(isPick) &&
    leftOk(r.left)
  );
}

function readAll(store: TextStore): DraftRecord[] {
  try {
    const parsed: unknown = JSON.parse(store.getItem(DRAFT_RECORD_KEY) ?? "[]");
    return Array.isArray(parsed) ? parsed.filter(isRecord) : [];
  } catch {
    return [];
  }
}

export interface RecordAsk {
  readonly league: string;
  /** {@link whoKey}; null while the server hasn't said who is signed in. */
  readonly who: string | null;
  /** The league's finished draft, when the platform names it. */
  readonly draftId?: string | undefined;
  /** ESPN keeps a league's number from year to year: its season must match too. */
  readonly season?: string | undefined;
}

export function loadDraftRecord(store: TextStore, ask: RecordAsk): DraftRecord | null {
  const found = readAll(store).find((record) => record.league === ask.league);
  if (found === undefined) return null;
  if (ask.who !== null && found.who !== ask.who) return null;
  if (ask.draftId !== undefined && found.draftId !== ask.draftId) return null;
  if (ask.season !== undefined && found.season !== ask.season) return null;
  return found;
}

/** The drafts this device saw to their end. */
export function draftsSeenDone(store: TextStore): readonly string[] {
  return readAll(store).map((record) => record.draftId);
}

/** The extension reads a league the moment its draft ends, and ESPN may not show the teams
 * yet: a read this soon after the draft that has none doesn't mean the draft was undone. */
export const TEAMS_SETTLE_MS = 2 * 3_600_000;

/** The record of an ESPN league's draft, when the league was last read there before the draft
 * was over or right after it: that read can still say the league hasn't drafted. */
export function draftedSinceRead(
  store: TextStore,
  league: { readonly leagueId: string; readonly readAt: string; readonly season?: string },
  who: string | null,
): DraftRecord | null {
  const { leagueId, readAt, season } = league;
  const found = loadDraftRecord(store, { league: `espn:${leagueId}`, who, season });
  if (typeof found?.at !== "number") return null;
  return found.at + TEAMS_SETTLE_MS > Date.parse(readAt) ? found : null;
}

export function saveDraftRecord(store: TextStore, record: DraftRecord): void {
  const before = readAll(store).find((other) => other.draftId === record.draftId);
  let kept: DraftRecord = { ...record, at: before?.at ?? record.at ?? Date.now() };
  // The list of who nobody took gives way first: the picks are the record.
  while (JSON.stringify(kept).length > RECORD_MOST && kept.left && kept.left.length > 0) {
    kept = { ...kept, left: kept.left.slice(0, -1) };
  }
  while (JSON.stringify(kept).length > RECORD_MOST && kept.picks.length > 0) {
    kept = { ...kept, picks: kept.picks.slice(0, -1) };
  }
  const others = readAll(store).filter((other) => other.league !== record.league);
  const next = JSON.stringify([...others, kept].slice(-RECORDS_KEPT));
  try {
    if (store.getItem(DRAFT_RECORD_KEY) !== next) store.setItem(DRAFT_RECORD_KEY, next);
  } catch {
    // Blocked or full storage: the Draft page shows no grade, as on another device.
  }
}
