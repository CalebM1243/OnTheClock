/**
 * The practice drafts this browser has finished: the grade, the odds and the team of each,
 * so the next one has something to be compared with. Kept here only (cleared on sign-out);
 * nothing is asked of the server for it.
 */
import type { TextStore } from "../dashboard/remembered";
import type { DraftSnapshot, TeamReport } from "../core/api.gen";
import { ordinal } from "../core/ordinal";
import { scoringWords } from "../site/league-setup";
import { boardOf, readBoard, type BoardData } from "../share/board-data";
import { PRACTICE_ID } from "./hand-copy";
import type { PracticeSettings, PracticeState } from "./load";

export const PAST_KEY = "ontheclock.practice.past.v1";
const LAST_KEY = "ontheclock.practice.last.v1";
export const MAX_PAST = 30;

export interface PastPlayer {
  readonly playerId: string | null;
  readonly name: string;
  readonly position: string | null;
  readonly nflTeam: string | null;
  /** Where he was taken ("4.07"), or for how much ("$23"). */
  readonly at: string;
}

/** A pick made with the advice hidden. */
export interface Choice {
  readonly pickNo: number;
  /** "4.07" */
  readonly at: string;
  readonly you: string;
  /** The panel's first choice for that turn. */
  readonly top: string;
  readonly same: boolean;
}

/** Where a draft that went back to a pick came from. */
export interface WentBack {
  /** The finished draft it started from. */
  readonly draftId: string;
  /** The round, and the pick, the person chose again. */
  readonly round: number;
  readonly pickNo: number;
}

export interface PastDraft {
  readonly draftId: string;
  /** When it was finished (epoch ms). */
  readonly at: number;
  /** Drafts with the same kind had the same league and settings: only those are compared. */
  readonly kind: string;
  /** "12 teams · PPR", as shown. */
  readonly label: string;
  readonly teams: number;
  readonly auction: boolean;
  readonly slot: number;
  readonly grade: string;
  readonly rank: number;
  /** The chance of making the playoffs (0 to 1); null when the report had none. */
  readonly playoffs: number | null;
  /** How many of the person's players "Finish for me" took. */
  readonly helped: number;
  /** Set when it started at a later round: that round, and how many of the person's players
   * were picked for them before it. */
  readonly from?: number;
  readonly picked?: number;
  /** The picks made with the advice hidden, beside the panel's own first choice then. */
  readonly choices: readonly Choice[];
  readonly team: readonly PastPlayer[];
  /** The whole board, for its picture; drafts kept before this have none. */
  readonly board?: BoardData;
  /** Set when it was started from a pick of an earlier draft. */
  readonly again?: WentBack;
}

/** The settings the draft on the screen was started with (they outlive a reload), and how
 * many players "Finish for me" has taken in it. */
export interface LastDraft {
  readonly draftId: string;
  readonly settings: PracticeSettings | null;
  readonly helped: number;
  readonly choices: readonly Choice[];
  /** The person drafts with the advice hidden (kept for the next draft too). */
  readonly alone: boolean;
  readonly again?: WentBack;
}

export const freshLast = (
  draftId: string,
  settings: PracticeSettings | null = null,
  alone = false,
): LastDraft => ({ draftId, settings, helped: 0, choices: [], alone });

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null;
const isCount = (v: unknown): v is number => typeof v === "number" && Number.isInteger(v) && v >= 0;
const isText = (v: unknown): v is string => typeof v === "string";
const isShare = (v: unknown): v is number => typeof v === "number" && v >= 0 && v <= 1;
const textOrNull = (v: unknown): string | null => (typeof v === "string" ? v : null);

function read(storage: TextStore, key: string): unknown {
  try {
    return JSON.parse(storage.getItem(key) || "null");
  } catch {
    return null;
  }
}

function write(storage: TextStore, key: string, value: unknown): void {
  try {
    storage.setItem(key, JSON.stringify(value));
  } catch {
    // Full or blocked storage: the draft goes on without it.
  }
}

function playerOf(v: unknown): PastPlayer | null {
  if (!isRecord(v) || typeof v.name !== "string" || typeof v.at !== "string") return null;
  return {
    playerId: textOrNull(v.playerId),
    name: v.name,
    position: textOrNull(v.position),
    nflTeam: textOrNull(v.nflTeam),
    at: v.at,
  };
}

function choicesOf(v: unknown): readonly Choice[] {
  if (!Array.isArray(v)) return [];
  return v.filter(
    (c): c is Choice =>
      isRecord(c) &&
      isCount(c.pickNo) &&
      isText(c.at) &&
      isText(c.you) &&
      isText(c.top) &&
      typeof c.same === "boolean",
  );
}

/** `{ again }` when what was kept says where the draft came from, else nothing. */
function againOf(v: unknown): { readonly again?: WentBack } {
  if (!isRecord(v)) return {};
  const { draftId, round, pickNo } = v;
  if (typeof draftId !== "string" || !isCount(round) || !isCount(pickNo)) return {};
  return { again: { draftId, round, pickNo } };
}

function draftOf(v: unknown): PastDraft | null {
  if (!isRecord(v) || !Array.isArray(v.team)) return null;
  const { draftId, at, kind, label, teams, slot, grade, rank, playoffs } = v;
  if (typeof draftId !== "string" || !PRACTICE_ID.test(draftId)) return null;
  if (!isText(kind) || !isText(label) || !isText(grade)) return null;
  if (![at, teams, slot, rank].every(isCount)) return null;
  const board = readBoard(v.board);
  return {
    ...(board === null ? {} : { board }),
    draftId,
    at: at as number,
    kind,
    label,
    teams: teams as number,
    auction: v.auction === true,
    slot: slot as number,
    grade,
    rank: rank as number,
    playoffs: isShare(playoffs) ? playoffs : null,
    helped: isCount(v.helped) ? v.helped : 0,
    choices: choicesOf(v.choices),
    team: v.team.map(playerOf).filter((p) => p !== null),
    ...againOf(v.again),
    ...(isCount(v.from) && v.from > 1
      ? { from: v.from, picked: isCount(v.picked) ? v.picked : 0 }
      : {}),
  };
}

/** The finished practice drafts, newest first. */
export function loadPast(storage: TextStore): readonly PastDraft[] {
  const raw = read(storage, PAST_KEY);
  if (!Array.isArray(raw)) return [];
  return raw
    .map(draftOf)
    .filter((d) => d !== null)
    .slice(0, MAX_PAST);
}

/** Adds a finished draft (once: a reload of its end changes nothing), or takes the newer
 * answer for one already there in its place. */
export function rememberPast(storage: TextStore, draft: PastDraft): readonly PastDraft[] {
  const past = loadPast(storage);
  const known = past.find((d) => d.draftId === draft.draftId);
  const next =
    known === undefined
      ? [draft, ...past].slice(0, MAX_PAST)
      : past.map((d) => (d === known ? { ...draft, at: known.at } : d));
  write(storage, PAST_KEY, next);
  return next;
}

export function forgetPast(storage: TextStore): void {
  write(storage, PAST_KEY, []);
}

export function loadLast(storage: TextStore, draftId: string | null): LastDraft | null {
  const raw = read(storage, LAST_KEY);
  if (draftId === null || !isRecord(raw) || raw.draftId !== draftId) return null;
  const settings = isRecord(raw.settings) ? (raw.settings as unknown as PracticeSettings) : null;
  return {
    draftId,
    settings,
    helped: isCount(raw.helped) ? raw.helped : 0,
    choices: choicesOf(raw.choices),
    alone: raw.alone === true,
    ...againOf(raw.again),
  };
}

/** Whether the last draft, whichever it was, was drafted with the advice hidden. */
export function lastAlone(storage: TextStore): boolean {
  const raw = read(storage, LAST_KEY);
  return isRecord(raw) && raw.alone === true;
}

export function saveLast(storage: TextStore, last: LastDraft): void {
  write(storage, LAST_KEY, last);
}

/** What makes two practice drafts comparable: the same league, or the same settings. The
 * draft spot is left out (that is what people change). */
export function kindOf(settings: PracticeSettings | null, draft: PracticeState): string {
  const { teams, rounds } = draft;
  if (settings === null) return `${teams}x${rounds}${draft.auction === null ? "" : " auction"}`;
  return drillKind(settings);
}

/** As {@link kindOfSettings}, but a draft that starts later stands apart. */
export function drillKind(settings: PracticeSettings): string {
  const from = settings.startRound;
  return `${kindOfSettings(settings)}${from === undefined ? "" : ` from ${from}`}`;
}

/** The same, for a draft that has not started yet. */
export function kindOfSettings(settings: PracticeSettings): string {
  if (settings.sleeperLeague) return `sleeper:${settings.sleeperLeague}`;
  if (settings.espnLeague) return `espn:${settings.espnLeague}`;
  const {
    slot: _slot,
    mode: _mode,
    picks: _picks,
    startRound: _from,
    early: _by,
    ...others
  } = settings;
  const { budget, ...rest } = others;
  const said = { ...rest, ...(settings.draftType === "auction" ? { budget } : {}) };
  return JSON.stringify(
    said,
    Object.keys(said)
      .concat(Object.keys(said.slots ?? {}))
      .sort(),
  );
}

function labelOf(settings: PracticeSettings | null, draft: PracticeState): string {
  const parts = [`${draft.teams} teams`];
  if (settings?.sleeperLeague) parts.push("Sleeper league");
  else if (settings?.espnLeague) parts.push("ESPN league");
  else if (settings !== null) {
    parts.push(scoringWords(settings.scoring));
    if (settings.lineup === "2qb") parts.push("2 QB");
    if (settings.lineup === "sf") parts.push("Superflex");
  }
  if (settings?.startRound !== undefined) parts.push(`from round ${settings.startRound}`);
  return parts.join(" · ");
}

/** "4.07" or "$23": where a pick was made. */
export function pickedAt(
  pick: { readonly round: number; readonly pickNo: number; readonly price: number | null },
  teams: number,
): string {
  if (pick.price !== null) return `$${pick.price}`;
  return `${pick.round}.${String(pick.pickNo - (pick.round - 1) * teams).padStart(2, "0")}`;
}

/** A finished draft's whole board; null until the live channel has sent every pick. */
export function finishedBoard(
  draft: PracticeState,
  snapshot: DraftSnapshot | null,
): BoardData | null {
  if (!draft.complete || snapshot === null || snapshot.picks.length < draft.picksMade) return null;
  return boardOf(snapshot.picks, {
    teams: draft.teams,
    rounds: draft.rounds,
    auction: draft.auction !== null,
    slot: draft.slot,
  });
}

/** The finished draft as it is kept. */
export function pastOf(
  draft: PracticeState,
  report: TeamReport,
  last: LastDraft | null,
  now: number,
  board: BoardData | null = null,
): PastDraft {
  const settings = last?.settings ?? null;
  return {
    ...(board === null ? {} : { board }),
    draftId: draft.draftId,
    at: now,
    kind: kindOf(settings, draft),
    label: labelOf(settings, draft),
    teams: draft.teams,
    auction: draft.auction !== null,
    slot: draft.slot,
    grade: report.grade,
    rank: report.powerRank,
    playoffs: report.playoffs,
    helped: last?.helped ?? 0,
    choices: last?.choices ?? [],
    team: draft.mine.map((pick) => ({
      playerId: pick.playerId,
      name: pick.name,
      position: pick.position,
      nflTeam: pick.nflTeam ?? null,
      at: pickedAt(pick, draft.teams),
    })),
    ...againOf(last?.again),
    ...((draft.startRound ?? 1) > 1 ? { from: draft.startRound, picked: draft.pickedForYou } : {}),
  };
}

const whole = (share: number): number => Math.round(share * 100);

/** Where this draft put the person, for the end card's big words. */
export const placed = (draft: PastDraft): string => `${ordinal(draft.rank)} of ${draft.teams}`;

/** How this draft did against the others of its kind: what follows its place. */
export function compared(draft: PastDraft, past: readonly PastDraft[]): string {
  const { playoffs } = draft;
  if (playoffs === null) return "in the power ranking.";
  const mine = `${whole(playoffs)}% playoff odds`;
  const others = past.filter(
    (d) => d.kind === draft.kind && d.draftId !== draft.draftId && d.playoffs !== null,
  );
  const [first, ...rest] = others;
  if (first === undefined) return `${mine}. Draft again and see if you can beat it.`;
  const best = rest.reduce((a, b) => ((b.playoffs ?? 0) > (a.playoffs ?? 0) ? b : a), first);
  const top = whole(best.playoffs ?? 0);
  const count = others.length + 1;
  if (whole(playoffs) > top) return `${mine}, your best in ${count} drafts like this one.`;
  if (whole(playoffs) === top) return `${mine}, level with your best in ${count} drafts.`;
  const from = best.auction ? "" : `, from spot ${best.slot}`;
  return `${mine}. Your best of ${count} is ${top}%${from}.`;
}

/** The newest grade from each draft spot, for drafts of one kind. */
export function gradesBySpot(
  kind: string,
  past: readonly PastDraft[],
): ReadonlyMap<number, string> {
  const out = new Map<number, string>();
  for (const d of past) if (d.kind === kind && !out.has(d.slot)) out.set(d.slot, d.grade);
  return out;
}

/** What "Finish for me" did in a draft. */
export const helpedWords = (n: number): string =>
  n === 1 ? "1 player was picked for you." : `${n} players were picked for you.`;

/** How often the person's own picks were the panel's first choice; null when none was made
 * with the advice hidden. */
export function agreedWords(choices: readonly Choice[]): string | null {
  if (choices.length === 0) return null;
  const same = choices.filter((c) => c.same).length;
  const picks = choices.length === 1 ? "pick" : "picks";
  return `On your own, you and the advice agreed on ${same} of ${choices.length} ${picks}.`;
}
