/** What the board's open squares can say: whom each team before the person is likely to
 * take (the odds already on the page), and the person's own plan in their own squares. No
 * advice is made or changed here. */
import type { AvailabilityReport, DraftSnapshot, LikelyPick, PlanRound } from "../core/api.gen";
import { percent } from "../core/format";
import { draftName } from "../core/short-name";
import { takenPlayers } from "../core/view";
import type { Guess } from "../ui/DraftBoard";
import { columnOf, holderOf } from "./pick-order";

/** Under this, a name would only look like knowledge: the positions are said instead. */
const NAMED_FROM = 0.15;

export interface Square extends Guess {
  readonly pickNo: number;
  readonly managerId: string;
  /** The likeliest players still free; empty in the person's own squares. */
  readonly likely: readonly LikelyPick[];
}

export const squareKey = (round: number, column: number): string => `${round}:${column}`;

/** Under this pick number and no earlier one is still to come. */
const from = (snapshot: DraftSnapshot): number =>
  snapshot.onTheClock?.pickNo ?? snapshot.picksMade + 1;

function likelySquare(
  pickNo: number,
  managerId: string,
  likely: readonly LikelyPick[],
): Square | null {
  const [first] = likely;
  if (first === undefined) return null;
  const same = { kind: "likely" as const, pickNo, managerId, likely };
  if (first.probability < NAMED_FROM) {
    const positions = [...new Set(likely.flatMap((p) => p.position ?? []))].slice(0, 2);
    if (positions.length === 0) return null;
    return { ...same, name: positions.join(" or "), detail: null };
  }
  const chance = percent(first.probability);
  const detail = first.position === null ? chance : `${first.position} · ${chance}`;
  return { ...same, name: draftName(first.name, first.position), detail };
}

/** The squares of the picks before the person's next turn. The odds may be a pick or two
 * old: a player taken since is left out. */
function likelySquares(
  snapshot: DraftSnapshot,
  report: AvailabilityReport | null,
  me: string | undefined,
  taken: ReadonlySet<string>,
): Square[] {
  if (report === null || report.managerId !== me) return [];
  const holder = holderOf(snapshot);
  const made = new Set(snapshot.picks.map((pick) => pick.pickNo));
  // A server from before this list existed sends none.
  const upcoming = (report.upcomingPicks as AvailabilityReport["upcomingPicks"] | undefined) ?? [];
  return upcoming.flatMap(({ pickNo, likely }) => {
    const who = holder(pickNo);
    if (pickNo < from(snapshot) || made.has(pickNo) || who === undefined || who === me) return [];
    const free = likely.filter((p) => !taken.has(p.playerId)).slice(0, 3);
    return likelySquare(pickNo, who, free) ?? [];
  });
}

/** The person's open squares: the plan's first choice for the round who is still free (a
 * second pick in the round gets the next one). */
function planSquares(
  snapshot: DraftSnapshot,
  rounds: readonly PlanRound[],
  me: string | undefined,
  taken: ReadonlySet<string>,
): Square[] {
  if (me === undefined) return [];
  const { teams, rounds: length } = snapshot.context.settings;
  const holder = holderOf(snapshot);
  const made = new Set(snapshot.picks.map((pick) => pick.pickNo));
  const free = new Map(
    rounds.map((r) => [r.round, (r.players ?? []).filter((p) => !taken.has(p.playerId))]),
  );
  const out: Square[] = [];
  for (let pickNo = from(snapshot); pickNo <= teams * length; pickNo += 1) {
    if (made.has(pickNo) || holder(pickNo) !== me) continue;
    const next = free.get(Math.ceil(pickNo / teams))?.shift();
    if (next === undefined) continue;
    out.push({
      kind: "plan",
      pickNo,
      managerId: me,
      likely: [],
      name: draftName(next.name, next.position),
      detail: next.position,
    });
  }
  return out;
}

/** Every open square with something to say, by {@link squareKey}. None in an auction (it
 * has no turns) or once the draft is over. */
export function openSquares(
  snapshot: DraftSnapshot,
  slot: number | null,
  report: AvailabilityReport | null,
  rounds: readonly PlanRound[],
): ReadonlyMap<string, Square> {
  const { settings, slotToManagerId } = snapshot.context;
  if (settings.draftType === "auction" || snapshot.status === "complete") return new Map();
  const me = slot === null ? undefined : slotToManagerId[String(slot)];
  const taken = takenPlayers(snapshot);
  const squares = [
    ...likelySquares(snapshot, report, me, taken),
    ...planSquares(snapshot, rounds, me, taken),
  ];
  return new Map(
    squares.map((square) => {
      const round = Math.ceil(square.pickNo / settings.teams);
      return [squareKey(round, columnOf(square.pickNo, settings)), square];
    }),
  );
}
