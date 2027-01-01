/** What the Our drafts page (issue #2715) says about the server's past drafts. */
import type { PastDraft, PastPick, SeasonDraftPick, SeasonDraftReport } from "../core/api.gen";
import { step, widest } from "./result-board";

/** The server's pick in the shape this year's board is drawn from. */
export function boardPick(pick: PastPick): SeasonDraftPick {
  return {
    pickNo: pick.pickNo,
    slot: pick.pickNo,
    round: pick.round,
    team: pick.team,
    name: pick.name,
    position: pick.position,
    amount: pick.amount,
    keeper: pick.keeper,
    value: pick.points ?? 0,
    expected: (pick.points ?? 0) - pick.over,
    over: pick.over,
    playerId: pick.playerId,
    ...(pick.club === null ? {} : { club: pick.club }),
    unrated: pick.unrated,
  };
}

export function boardReport(draft: PastDraft): SeasonDraftReport {
  return {
    kind: draft.kind,
    teams: draft.teams,
    weeksGraded: 0,
    picks: draft.picks.map(boardPick),
    readAt: null,
    teamNames: {},
    curve: [],
    teamDrafts: [],
    steals: [],
    busts: [],
    roundBests: [],
  };
}

const judged = (pick: PastPick): boolean => !pick.keeper && !pick.unrated;

/** The pick furthest over its slot; `null` when none beat it. */
export function bestPick(draft: PastDraft): PastPick | null {
  const over = draft.picks.filter((p) => judged(p) && p.over > 0);
  return over.sort((a, b) => b.over - a.over)[0] ?? null;
}

export const TOP = 12;

/** The last player taken (in an auction the cheapest bought) who finished among the best
 * twelve at his position. */
export function lateFind(draft: PastDraft): PastPick | null {
  const top = draft.picks.filter((p) => judged(p) && p.rank !== null && p.rank <= TOP);
  const late = (a: PastPick, b: PastPick): number =>
    draft.kind === "auction" ? (a.amount ?? 0) - (b.amount ?? 0) : b.pickNo - a.pickNo;
  return top.sort(late)[0] ?? null;
}

export const firstRound = (draft: PastDraft): readonly PastPick[] =>
  draft.picks.filter((p) => p.round === 1);

const BANDS: readonly (readonly [string, number, number])[] = [
  ["Rounds 1-3", 1, 3],
  ["Rounds 4-6", 4, 6],
  ["Rounds 7-10", 7, 10],
  ["Round 11 on", 11, Infinity],
];

export interface Band {
  readonly label: string;
  readonly beat: number;
  readonly matched: number;
  readonly missed: number;
}

/** Your judged picks over every season that has your column, by where you took them:
 * green beat the slot, the middle color matched it, red missed. */
export function youByRound(drafts: readonly PastDraft[]): readonly Band[] {
  const mine = drafts.flatMap((draft) => {
    const picks = draft.picks.map(boardPick);
    const scale = widest(picks);
    return picks
      .filter((p) => p.team === draft.myTeam)
      .flatMap((p) => {
        const color = step(p, scale);
        return color === null ? [] : [{ round: p.round, color }];
      });
  });
  return BANDS.map(([label, from, to]) => {
    const here = mine.filter((p) => p.round >= from && p.round <= to);
    return {
      label,
      beat: here.filter((p) => p.color >= 3).length,
      matched: here.filter((p) => p.color === 2).length,
      missed: here.filter((p) => p.color <= 1).length,
    };
  }).filter((band) => band.beat + band.matched + band.missed > 0);
}
