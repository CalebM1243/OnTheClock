/**
 * The draft as far as its picks have been shown (`clock.ts`). The server's board is ahead
 * of the page while the other teams pick one at a time; everything the page draws of it
 * goes through here, so a pick is never in one place and not in another.
 */
import type { DraftPick, DraftSnapshot } from "../core/api.gen";
import { bareId } from "../core/player-id";
import type { BoardNow } from "./clock";
import type { PracticePick, PracticePlayer, PracticeState } from "./load";

/** As many of the latest picks as the server's answer has. */
const LATEST = 12;

/** The server's board as the clock reads it. */
export function boardNow(draft: PracticeState, snapshot: DraftSnapshot | null): BoardNow {
  const { clock, mine } = draft;
  const kept = (snapshot?.picks ?? []).filter((p) => p.isKeeper).map((p) => p.pickNo);
  return {
    draftId: draft.draftId,
    real: clock === null ? draft.totalPicks : clock.pickNo - 1,
    yours: draft.yourTurn && clock !== null ? clock.pickNo : null,
    teams: draft.teams,
    mine: new Map(mine.filter((p) => !p.kept).map((p) => [p.pickNo, p.name])),
    kept: new Set([...kept, ...mine.filter((p) => p.kept).map((p) => p.pickNo)]),
  };
}

function teamName(draft: PracticeState, slot: number): string {
  return draft.leaguemates.find((m) => m.slot === slot)?.name ?? "Another team";
}

const asRecent = (draft: PracticeState, pick: DraftPick): PracticePick => ({
  isYou: pick.manager.platformId === draft.managerId,
  kept: pick.isKeeper,
  name: pick.player.name,
  nflTeam: pick.player.nflTeam,
  pickNo: pick.pickNo,
  playerId: bareId(pick.player.platformId),
  position: pick.player.position,
  price: null,
  round: pick.round,
  // A traded pick is its new team's.
  team: teamName(draft, pick.manager.draftSlot ?? pick.draftSlot),
});

/** Every pick on the server's board the page knows of, kept players apart. */
function picksOf(draft: PracticeState, snapshot: DraftSnapshot | null): readonly PracticePick[] {
  const byNo = new Map<number, PracticePick>();
  // The panel's board can be a moment behind (or, after a pick is taken back, ahead).
  if (snapshot?.picksMade === draft.picksMade) {
    for (const pick of snapshot.picks) {
      if (!pick.isKeeper) byNo.set(pick.pickNo, asRecent(draft, pick));
    }
  }
  for (const pick of [...draft.recent, ...draft.mine]) if (!pick.kept) byNo.set(pick.pickNo, pick);
  return [...byNo.values()].sort((a, b) => a.pickNo - b.pickNo);
}

export interface AsShown {
  readonly draft: PracticeState;
  readonly snapshot: DraftSnapshot | null;
  /** Picks the server has made that the page has not shown, first to last. */
  readonly coming: readonly PracticePick[];
  /** Whose pick is shown next, and which it is. */
  readonly next: { readonly team: string; readonly at: string };
  /** The person has a turn after these; false: they are the draft's last. */
  readonly toYou: boolean;
}

/** The slot picking at `pickNo` when the page has nothing better: a snake's order. */
function snakeSlot(pickNo: number, teams: number): number {
  const at = (pickNo - 1) % teams;
  return Math.ceil(pickNo / teams) % 2 === 1 ? at + 1 : teams - at;
}

export function asShown(
  draft: PracticeState,
  snapshot: DraftSnapshot | null,
  shown: number,
): AsShown {
  const all = picksOf(draft, snapshot);
  const pickNo = shown + 1;
  const next = all.find((p) => p.pickNo === pickNo);
  const at =
    snapshot?.picks.find((p) => p.pickNo === pickNo)?.draftSlot ?? snakeSlot(pickNo, draft.teams);
  const round = Math.ceil(pickNo / draft.teams);
  const roundPick = pickNo - (round - 1) * draft.teams;
  const team = next?.team ?? teamName(draft, at);
  const seen = (p: { readonly pickNo: number }): boolean => p.pickNo <= shown;
  const coming = all.filter((p) => !seen(p));
  return {
    draft: {
      ...draft,
      picksMade: draft.picksMade - coming.length,
      recent: all.filter(seen).slice(-LATEST),
      mine: draft.mine.filter((p) => p.kept || seen(p)),
      clock: { managerId: "", pickNo, round, roundPick, slot: at },
      clockTeam: team,
      yourTurn: false,
      complete: false,
    },
    snapshot: snapshot && {
      ...snapshot,
      picks: snapshot.picks.filter((p) => p.isKeeper || seen(p)),
    },
    coming,
    next: { team, at: `${round}.${String(roundPick).padStart(2, "0")}` },
    toYou: !draft.complete,
  };
}

/** The players left with those put back whose pick is still to be shown. What the page
 * knew of one before (his usual pick) is kept; one it never saw stands where he goes. */
export function withComing(
  left: readonly PracticePlayer[],
  coming: readonly PracticePick[],
  known: ReadonlyMap<string, PracticePlayer>,
  asked: { readonly query: string; readonly position: string | null },
): readonly PracticePlayer[] {
  const words = asked.query.trim().toLowerCase();
  const back: { readonly player: PracticePlayer; readonly place: number }[] = [];
  const here = new Set(left.map((p) => p.playerId));
  for (const pick of coming) {
    const id = pick.playerId ?? "";
    if (id === "" || here.has(id)) continue;
    if (asked.position !== null && pick.position !== asked.position) continue;
    if (!pick.name.toLowerCase().includes(words)) continue;
    const { name, nflTeam } = pick;
    const player = known.get(id) ?? {
      playerId: id,
      name,
      position: pick.position,
      nflTeam,
      adp: null,
    };
    back.push({ player, place: player.adp ?? pick.pickNo });
  }
  if (back.length === 0) return left;
  const rows = [...left.map((player) => ({ player, place: player.adp ?? 999 })), ...back];
  return rows.sort((a, b) => a.place - b.place).map((row) => row.player);
}
