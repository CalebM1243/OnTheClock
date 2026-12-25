/**
 * What the "This week" tab lists, worked out from the two answers the page already reads
 * (the lineup and the waiver advice). No new advice and no server call: this only orders
 * and words what those two tabs say, and leaves out what would undo a lineup change.
 *
 * Order: lineup holes, then lineup changes, then at most 3 waiver moves, then the defense
 * to stream. Within a group the server's order is kept.
 */
import { DEFENDER_HOLE, DEFENDER_SLOTS } from "../core/idp";
import { coverTexts } from "./cover";
import { orderText } from "./order";
import type {
  LineupHoleOut,
  LineupOut,
  LineupPlayerOut,
  LineupSwapOut,
  WaiverAdvice,
  WaiverMove,
  WaiverStream,
} from "../core/api.gen";
import type { LoadedLineup } from "./lineup-load";
import type { Loaded } from "./load";
import type { PicPlayer } from "../ui/PlayerPic";
import { shownPoints } from "./counted";
import { dayAndTime, deadline, swapPlayers } from "./Lineup";

/** A title without its closing full stop. */
const bare = (text: string): string => text.replace(/\.$/, "");

const gain = (value: number): string =>
  `${value >= 0 ? "+" : "−"}${Math.abs(value).toFixed(1)} pts`;

/** At most this many waiver moves are listed; the rest are on the Waivers tab. */
export const MAX_PICKUPS = 3;

/** A player in a row: his picture, position and team, and what he is projected to score. */
export interface Who {
  readonly player: PicPlayer;
  /** "13.1 pts", or null where the row's own number already says it. */
  readonly points: string | null;
}

/** One thing to do: what, how many points it is worth, and by when, if that is known. */
export interface Job {
  readonly key: string;
  readonly text: string;
  /** The points as the tab it came from words them: "+3.4 pts", or "8.1 pts" for a defense. */
  readonly points: string | null;
  readonly by: string | null;
  /** What the row shows: what to do in bold ("Start Ann") beside the player it is about,
   * and what goes with it ("Sit Bob") beside the player who makes room. */
  readonly title: string;
  readonly who: Who | null;
  readonly detail: string | null;
  readonly other: Who | null;
  /** Other players who change spots with it: "Move Cal to FLEX". */
  readonly moves: string | null;
  /** "this week", "next weeks": small, under the points. */
  readonly span: string | null;
  /** A player who can't play, as a word: "IR", "Doubtful". */
  readonly status: string | null;
  /** The tab it came from: tapping the row opens it. */
  readonly from: "lineup" | "waivers";
}

/** The waiver rows, and what was left off them. */
export interface Pickups {
  readonly pickups: readonly Job[];
  /** Pickups not listed here because one would drop a player a lineup change starts. */
  readonly leftOut: number;
  /** Pickups past the three listed. */
  readonly more: number;
}

function swapParts(swap: LineupSwapOut): string[] {
  return [
    ...(swap.start === null ? [] : [`start ${swap.start.name}`]),
    ...(swap.sit === null ? [] : [`sit ${swap.sit.name}`]),
    ...swap.moves.map((move) => `move ${move.player.name} to ${move.slot.replace("_", " ")}`),
  ];
}

/** "Start A, sit B." */
function sentence(parts: readonly string[]): string {
  const text = parts.join(", ");
  return `${text.charAt(0).toUpperCase()}${text.slice(1)}.`;
}

/** A lineup player, with the number the advice counts him for. */
const starter = (player: LineupPlayerOut | null): Who | null =>
  player === null ? null : { player, points: `${shownPoints(player).toFixed(1)} pts` };

/** A player whose own points are not what the row is about. */
const plain = (player: PicPlayer | null): Who | null =>
  player === null ? null : { player, points: null };

/** "Move Cal to FLEX, move Dee to WR", or null when nobody changes spots. */
function movesText(swap: LineupSwapOut): string | null {
  const parts = swapParts({ ...swap, start: null, sit: null });
  return parts.length === 0 ? null : bare(sentence(parts));
}

/** The two halves of a swap: who goes in, and who comes out. */
function halves(swap: LineupSwapOut): Pick<Job, "title" | "who" | "detail" | "other" | "moves"> {
  const { start, sit } = swap;
  const out = sit === null ? null : `Sit ${sit.name}`;
  if (start === null) {
    // Nobody comes in from the bench: the one who sits (or the moves) leads the row.
    const moves = movesText(swap);
    return sit === null
      ? {
          title: moves ?? "",
          who: plain(swap.moves[0]?.player ?? null),
          detail: null,
          other: null,
          moves: null,
        }
      : { title: out ?? "", who: starter(sit), detail: null, other: null, moves };
  }
  return {
    title: `Start ${start.name}`,
    who: starter(start),
    detail: out,
    other: starter(sit),
    moves: movesText(swap),
  };
}

const by = (players: readonly (LineupPlayerOut | null)[]): string | null => {
  const at = deadline(players);
  return at === null ? null : `Before ${dayAndTime(at, Date.now())}`;
};

/** Reasons that mean he can't play this week. */
const CANT_PLAY = /^(out|ir|pup|nfi|sus|suspended|bye|injured reserve)\b/i;

/** The words for a hole as the page shows them: "Fix QB: Ann can't play", "Fix RB: Bo is
 * Doubtful", "Fill K: the spot is empty". */
export function holeTitle(hole: LineupHoleOut): string {
  if (hole.player === null) return `Fill ${hole.slot}: the spot is empty`;
  const name = `Fix ${hole.slot}: ${hole.player.name}`;
  if (CANT_PLAY.test(hole.reason.trim())) return `${name} can't play`;
  if (hole.reason === "no game or no points projected") return `${name} has no points projected`;
  return `${name} is ${hole.reason}`;
}

function holeJob(hole: LineupHoleOut, i: number, cover: string): Job {
  const key = `hole-${hole.slot}-${i}`;
  const seat = hole.player === null ? `${hole.slot} is empty` : `${hole.slot}: ${hole.player.name}`;
  const who =
    hole.player === null
      ? `${hole.slot} is empty`
      : `${hole.slot}: ${hole.player.name} (${hole.reason})`;
  if (hole.fix === null) {
    const defender = DEFENDER_SLOTS.includes(hole.slot);
    const none = defender
      ? DEFENDER_HOLE
      : `Nobody on your bench can start there.${cover === "" ? "" : ` ${cover}`}`;
    return {
      key,
      text: `${holeTitle(hole)}. ${none}`,
      points: null,
      by: null,
      title: holeTitle(hole),
      who: plain(hole.player),
      detail: none,
      other: null,
      moves: null,
      span: null,
      // The title already says "is Doubtful" or "has no points projected"; only "can't play"
      // leaves the reason (Out, IR, bye) to the tag.
      status: hole.player !== null && CANT_PLAY.test(hole.reason.trim()) ? hole.reason : null,
      from: "lineup",
    };
  }
  const fix = sentence(swapParts({ ...hole.fix, sit: null }));
  return {
    key,
    text: `Fix ${who}. ${fix}`,
    points: gain(hole.fix.pointsChange),
    by: by([hole.player, ...swapPlayers(hole.fix)]),
    ...halves({ ...hole.fix, sit: null }),
    detail: `Fix ${seat}`,
    other: plain(hole.player),
    span: "this week",
    status: hole.player === null ? null : hole.reason,
    from: "lineup",
  };
}

function changeJob(swap: LineupSwapOut): Job {
  return {
    key: `change-${swap.start?.playerId}-${swap.sit?.playerId}`,
    text: sentence(swapParts(swap)),
    points: gain(swap.pointsChange),
    by: by(swapPlayers(swap)),
    ...halves(swap),
    span: "this week",
    status: null,
    from: "lineup",
  };
}

/** Every player a lineup change starts or moves: a pickup must not drop one of them. */
function keptByLineup(lineup: LineupOut): Set<string> {
  const swaps = [
    ...lineup.changes,
    ...lineup.holes.flatMap((h) => (h.fix === null ? [] : [h.fix])),
  ];
  return new Set(
    swaps.flatMap((swap) =>
      [swap.start, ...swap.moves.map((move) => move.player)].flatMap((p) =>
        p === null ? [] : [p.playerId],
      ),
    ),
  );
}

/** How long the points hold, small, under them. */
function weeksShort(move: WaiverMove): string {
  if (move.fromNextWeek) return "from next week";
  const weeks = move.weeksLeft;
  if (typeof weeks !== "number") return "next weeks";
  return weeks === 1 ? "this week" : `${weeks} weeks`;
}

type Addable = WaiverMove["addable"];

/** "Claim" when it can only be claimed; otherwise "Add". */
const verb = (addable: Addable | undefined): string => (addable === "claim" ? "Claim" : "Add");

/** The small-line words for a pickup that can't be added at once. */
function howNote(addable: Addable | undefined, name: string): string | null {
  if (addable === "no") return `${name} can't be added today`;
  if (addable === "unknown") return `Check that ${name} isn't on waivers`;
  return null;
}

const bidText = (bid: number | null): string => (bid === null ? "" : ` (bid\u00a0$${bid})`);

const joined = (parts: readonly (string | null)[]): string | null => {
  const kept = parts.filter((part): part is string => part !== null);
  return kept.length === 0 ? null : kept.join(" · ");
};

function moveJob(move: WaiverMove): Job {
  const what =
    move.drop !== null
      ? `, drop ${move.drop.name}`
      : move.toIr
        ? `, move ${move.toIr.name} to IR`
        : "";
  return {
    key: `add-${move.add.playerId}`,
    text: `${verb(move.addable)} ${move.add.name}${bidText(move.bid)}${what}.`,
    points: `+${move.gain.toFixed(1)} pts`,
    by: joined([orderText(move) || null, howNote(move.addable, move.add.name)]),
    title: `${verb(move.addable)} ${move.add.name}${bidText(move.bid)}`,
    who: plain(move.add),
    detail:
      move.drop !== null
        ? `Drop ${move.drop.name}`
        : move.toIr
          ? `Move ${move.toIr.name} to IR`
          : null,
    other: plain(move.drop ?? move.toIr ?? null),
    moves: null,
    span: weeksShort(move),
    status: null,
    from: "waivers",
  };
}

function streamJob(stream: WaiverStream): Job {
  const full = stream.needsDrop && stream.drop === null;
  const drop = stream.drop === null ? "" : `, drop ${stream.drop.name}`;
  return {
    key: `stream-${stream.add.playerId}`,
    text: `${verb(stream.addable)} ${stream.add.name}${bidText(stream.bid)}${drop}.`,
    points: `${stream.addPoints.toFixed(1)} pts`,
    by: joined([
      howNote(stream.addable, stream.add.name),
      full ? "Your roster is full, so drop someone to make room" : null,
      "For this week only",
    ]),
    title: `${verb(stream.addable)} ${stream.add.name}${bidText(stream.bid)}`,
    who: plain({ ...stream.add, position: "DEF" }),
    detail: stream.drop === null ? null : `Drop ${stream.drop.name}`,
    other: plain(stream.drop),
    moves: null,
    span: "this week",
    status: null,
    from: "waivers",
  };
}

/** A knocked-out team, or a league that is over, has no pickups to make. */
function isOver(advice: WaiverAdvice): boolean {
  return advice.guillotine?.youAreOut === true || advice.guillotine?.over === true;
}

/** The players to take out of IR, before any pickup: nobody can be added until it is done. */
export function irJobs(advice: WaiverAdvice): Job[] {
  if (isOver(advice)) return [];
  return (advice.irReturns ?? []).map((back) => {
    const dropHim = back.drop?.playerId === back.player.playerId;
    const room = back.noRoom
      ? "Your roster is full: choose who goes yourself"
      : back.toIr !== null
        ? `Move ${back.toIr.name} to IR to make room`
        : back.drop !== null && !dropHim
          ? `Drop ${back.drop.name} to make room`
          : null;
    return {
      key: `ir-${back.player.playerId}`,
      text: dropHim ? `Drop ${back.player.name}.` : `Move ${back.player.name} out of IR.`,
      points: null,
      by:
        advice.addsOff === true
          ? "He may not stay in IR"
          : "You can't add anyone until this is done",
      title: bare(dropHim ? `Drop ${back.player.name}.` : `Move ${back.player.name} out of IR.`),
      who: plain(back.player),
      detail: room,
      other: plain(back.noRoom || dropHim ? null : (back.toIr ?? back.drop)),
      moves: null,
      span: null,
      status: null,
      from: "waivers" as const,
    };
  });
}

/** Whether the lineup has anything to change: a hole nobody can fill is not a change. */
export function hasChange(lineup: LineupOut): boolean {
  return changeCount(lineup) > 0;
}

/** How many lineup changes there are to make: the swaps, and the holes that have a fix. */
export function changeCount(lineup: LineupOut): number {
  return lineup.changes.length + lineup.holes.filter((hole) => hole.fix !== null).length;
}

/** The lineup's jobs. Nothing for a knocked-out team (no seats): its tab says why. */
export function lineupJobs(lineup: LineupOut, advice: WaiverAdvice | null = null): Job[] {
  if (lineup.best.length === 0) return [];
  const covers = coverTexts(lineup.holes, advice);
  return [
    ...lineup.holes.map((hole, i) => holeJob(hole, i, covers[i] ?? "")),
    ...lineup.changes.map(changeJob),
  ];
}

/** The pickups, worked out apart from the lineup: one that would drop a player a listed
 * lineup change starts is left out and counted. Without a lineup answer, none is left out. */
export function pickupJobs(advice: WaiverAdvice, lineup: LineupOut | null): Pickups {
  if (isOver(advice)) return { pickups: [], leftOut: 0, more: 0 };
  const kept = lineup === null ? new Set<string>() : keptByLineup(lineup);
  const clashes = (drop: { readonly playerId: string } | null): boolean =>
    drop !== null && kept.has(drop.playerId);
  const listed: WaiverMove[] = [];
  let leftOut = 0;
  let more = 0;
  for (const move of advice.moves) {
    if (clashes(move.drop)) leftOut += 1;
    else if (listed.length >= MAX_PICKUPS) more += 1;
    else if (!waitsOnlyForListed(move, listed)) leftOut += 1;
    else listed.push(move);
  }
  // A server from before the stream sends no betting lines: no defense swap then.
  const streams = advice.linesAt ? advice.streams : [];
  const stream = streams.find((s) => !clashes(s.drop));
  if (streams.length > 0 && stream === undefined) leftOut += 1;
  return {
    pickups: [...listed.map(moveJob), ...(stream === undefined ? [] : [streamJob(stream)])],
    leftOut,
    more,
  };
}

/** A pickup that only makes sense after another is listed only below the ones it waits
 * for, so nobody drops a player (their only quarterback) for an add that isn't made yet. */
function waitsOnlyForListed(move: WaiverMove, listed: readonly WaiverMove[]): boolean {
  const after = (move as { readonly after?: WaiverMove["after"] }).after ?? [];
  return after.every((player) => listed.some((l) => l.add.playerId === player.playerId));
}

export const LEAGUE_OVER = "This league is over, so there are no more moves to make.";

/** "Nothing to do" is only true when both answers are in, the set lineup is known, no
 * move is held back by locked players, and nothing is listed. */
export function nothingToDo(
  lineup: LineupOut | null,
  advice: WaiverAdvice | null,
  rows: number,
): boolean {
  if (lineup === null || advice === null || rows > 0) return false;
  const quiet = lineup.best.length > 0 && lineup.startersKnown;
  return quiet && advice.lockHold === "" && advice.guillotine?.over !== true;
}

const weekOf = (mine: LineupOut | null, theirs: WaiverAdvice | null): number | undefined =>
  (mine ?? theirs)?.week;

/** What the two answers come to, so far. */
export function workOut(lineup: LoadedLineup | null, advice: Loaded | null) {
  const mine = lineup?.kind === "ok" ? lineup.lineup : null;
  const theirs = advice?.kind === "ok" ? advice.advice : null;
  const jobs = mine === null ? [] : lineupJobs(mine, theirs);
  const ir = theirs === null ? [] : irJobs(theirs);
  // A pickup is checked against the lineup changes, so it waits for the lineup's answer.
  const picked = theirs !== null && lineup !== null ? pickupJobs(theirs, mine) : null;
  return {
    mine,
    theirs,
    picked,
    changes: mine === null ? 0 : changeCount(mine),
    ir,
    jobs,
    count: ir.length + jobs.length + (picked?.pickups.length ?? 0),
    week: weekOf(mine, theirs),
    waiting: theirs !== null && lineup === null,
  };
}

export type Work = ReturnType<typeof workOut>;
