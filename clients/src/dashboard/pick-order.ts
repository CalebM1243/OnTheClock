/** Whose turn a pick is, in a draft with a pick order: for the live board (`LiveGrid.tsx`) and
 * the strip of picks under the clock (`PickStrip.tsx`). */
import type { DraftSnapshot } from "../core/api.gen";
import { teamChoices } from "../core/view";

/** The column of a pick in a draft with a pick order (a snake turns round each round,
 * from the reversal round on the other way). */
export function columnOf(pickNo: number, settings: DraftSnapshot["context"]["settings"]): number {
  const { teams, draftType, reversalRound } = settings;
  const round = Math.ceil(pickNo / teams);
  const inRound = pickNo - (round - 1) * teams;
  let backwards = draftType === "snake" && round % 2 === 0;
  if (draftType === "snake" && reversalRound > 0 && round >= reversalRound) backwards = !backwards;
  return backwards ? teams + 1 - inRound : inRound;
}

export interface NextUp {
  readonly pickNo: number;
  readonly team: string;
  readonly mine: boolean;
}

/** Who makes a pick, by manager id: the server's own word for each team's next one, and
 * after that the draft's order with its traded picks. */
export function holderOf(snapshot: DraftSnapshot): (pickNo: number) => string | undefined {
  const { context, turns } = snapshot;
  const { settings, slotToManagerId, tradedPicks } = context;
  return (pickNo) => {
    const said = turns.find((turn) => turn.nextPickNo === pickNo);
    if (said !== undefined) return said.managerId;
    const first = slotToManagerId[String(columnOf(pickNo, settings))];
    const round = Math.ceil(pickNo / settings.teams);
    const sold = tradedPicks.find((t) => t.round === round && t.originalManagerId === first);
    return sold?.ownerManagerId ?? first;
  };
}

/** The picks after the one on the clock, in order, up to the person's next one or `most` of
 * them. Traded picks count for who holds them now; keepers' places are passed over. */
export function nextUp(snapshot: DraftSnapshot, slot: number | null, most: number): NextUp[] {
  const { context, onTheClock, picks } = snapshot;
  const { settings, slotToManagerId } = context;
  if (onTheClock === null || settings.draftType === "auction") return [];
  const names = new Map(
    teamChoices(snapshot).map((team) => [slotToManagerId[String(team.slot)], team.name]),
  );
  const me = slot === null ? undefined : slotToManagerId[String(slot)];
  const made = new Set(picks.map((pick) => pick.pickNo));
  const holder = holderOf(snapshot);
  const out: NextUp[] = [];
  const last = settings.teams * settings.rounds;
  for (let pickNo = onTheClock.pickNo + 1; pickNo <= last && out.length < most; pickNo += 1) {
    if (made.has(pickNo)) continue;
    const who = holder(pickNo);
    const mine = me !== undefined && who === me;
    out.push({ pickNo, team: names.get(who) ?? "", mine });
    if (mine) break;
  }
  return out;
}
