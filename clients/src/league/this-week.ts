/**
 * What the "This week" tab lists, worked out from the two answers the page already reads
 * (the lineup and the waiver advice). No new advice and no server call: this only orders
 * and words what those two tabs say, and leaves out what would undo a lineup change.
 *
 * Order: lineup holes, then lineup changes, then at most 3 waiver moves, then the defense
 * to stream. Within a group the server's order is kept.
 */
import type {
  LineupHoleOut,
  LineupOut,
  LineupPlayerOut,
  LineupSwapOut,
  WaiverAdvice,
  WaiverMove,
  WaiverStream,
} from "../core/api.gen";
import { dayAndTime, deadline, swapPlayers } from "./Lineup";

const gain = (value: number): string =>
  `${value >= 0 ? "+" : "−"}${Math.abs(value).toFixed(1)} pts`;

/** At most this many waiver moves are listed; the rest are on the Waivers tab. */
export const MAX_PICKUPS = 3;

/** One thing to do: what, how many points it is worth, and by when, if that is known. */
export interface Job {
  readonly key: string;
  readonly text: string;
  /** The points as the tab it came from words them: "+3.4 pts", or "8.1 pts" for a defense. */
  readonly points: string | null;
  readonly by: string | null;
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

const by = (players: readonly (LineupPlayerOut | null)[]): string | null => {
  const at = deadline(players);
  return at === null ? null : `Before ${dayAndTime(at)}`;
};

function holeJob(hole: LineupHoleOut, i: number): Job {
  const key = `hole-${hole.slot}-${i}`;
  if (hole.fix === null) {
    const empty =
      hole.player === null ? `${hole.slot} is empty` : `${hole.slot}: ${hole.player.name}`;
    return {
      key,
      text: `${empty}, and nobody on your bench can start there.`,
      points: null,
      by: null,
      from: "lineup",
    };
  }
  return {
    key,
    text: `Fix ${hole.slot}: ${sentence(swapParts({ ...hole.fix, sit: null }))}`,
    points: gain(hole.fix.pointsChange),
    by: by([hole.player, ...swapPlayers(hole.fix)]),
    from: "lineup",
  };
}

function changeJob(swap: LineupSwapOut): Job {
  return {
    key: `change-${swap.start?.playerId}-${swap.sit?.playerId}`,
    text: sentence(swapParts(swap)),
    points: gain(swap.pointsChange),
    by: by(swapPlayers(swap)),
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

function weeksText(weeks: number | null | undefined): string | null {
  if (typeof weeks !== "number") return null;
  return weeks === 1 ? "This week" : `Over ${weeks} weeks`;
}

function moveJob(move: WaiverMove): Job {
  const what =
    move.drop !== null
      ? `, drop ${move.drop.name}`
      : move.toIr
        ? `, move ${move.toIr.name} to IR`
        : "";
  return {
    key: `add-${move.add.playerId}`,
    text: `Add ${move.add.name}${what}.`,
    points: `+${move.gain.toFixed(1)} pts`,
    by: move.fromNextWeek ? "From next week" : weeksText(move.weeksLeft),
    from: "waivers",
  };
}

function streamJob(stream: WaiverStream): Job {
  const out = stream.drop ?? stream.current;
  return {
    key: `stream-${stream.add.playerId}`,
    text: `Add ${stream.add.name}${out === null ? "" : `, drop ${out.name}`}.`,
    points: `${stream.addPoints.toFixed(1)} pts`,
    by: "For this week only",
    from: "waivers",
  };
}

/** The lineup's jobs. Nothing for a knocked-out team (no seats): its tab says why. */
export function lineupJobs(lineup: LineupOut): Job[] {
  if (lineup.best.length === 0) return [];
  return [...lineup.holes.map(holeJob), ...lineup.changes.map(changeJob)];
}

/** The pickups, worked out apart from the lineup: one that would drop a player a listed
 * lineup change starts is left out and counted. Without a lineup answer, none is left out. */
export function pickupJobs(advice: WaiverAdvice, lineup: LineupOut | null): Pickups {
  const kept = lineup === null ? new Set<string>() : keptByLineup(lineup);
  const clashes = (drop: { readonly playerId: string } | null): boolean =>
    drop !== null && kept.has(drop.playerId);
  const moves = advice.moves.filter((move) => !clashes(move.drop));
  // A server from before the stream sends no betting lines: no defense swap then.
  const streams = advice.linesAt ? advice.streams : [];
  const stream = streams.find((s) => !clashes(s.drop ?? s.current));
  const leftOut =
    advice.moves.length - moves.length + (streams.length > 0 && stream === undefined ? 1 : 0);
  return {
    pickups: [
      ...moves.slice(0, MAX_PICKUPS).map(moveJob),
      ...(stream === undefined ? [] : [streamJob(stream)]),
    ],
    leftOut,
    more: Math.max(0, moves.length - MAX_PICKUPS),
  };
}
