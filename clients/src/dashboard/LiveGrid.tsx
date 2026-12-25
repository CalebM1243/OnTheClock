/** The live draft's board, from the channel's snapshot (`dashboard/live-board.tsx`). */
import type { JSX } from "preact";
import { useMemo } from "preact/hooks";

import type { DraftPick, DraftSnapshot } from "../core/api.gen";
import { teamChoices } from "../core/view";
import { DraftGrid, type BoardTeam } from "../ui/DraftBoard";
import { DRAFT_BOARD_CSS } from "../ui/draft-board.styles";

/** The board fills the tab and scrolls inside it. A computer shows the whole draft: the
 * lists beside it step aside while the board is open. On a phone on its side the page scrolls,
 * so the board keeps a height of its own there, under the pinned clock. */
const LIVE_CSS = `${DRAFT_BOARD_CSS}
@media (min-width: 1280px) {
  .otc[data-rails]:has(.otp-live) { grid-template-columns: minmax(0, 1fr); grid-template-areas: "head" "clock" "main"; }
  .otc[data-rails]:has(.otp-live) > .otc-rail { display: none; }
  .otp-live .otp-board-grid { --cell: 95px; }
  .otp-live .otp-board-grid td { padding: 4px; }
  .otp-live .otp-face { width: 28px; height: 28px; }
  .otp-live .otp-cell-line { gap: 4px; }
}
.otc-body > .otp-grid-box { flex: 1 1 auto; min-height: 200px; max-height: none; }
@media (pointer: coarse) and (max-height: 500px) { .otc-body > .otp-grid-box { flex: none; max-height: calc(100dvh - 68px); } }
.otp-live .otp-board-grid td[data-next] { box-shadow: inset 0 0 0 2px var(--ot-accent-mark); }
.otp-live .otp-board-grid td[data-now]:not([data-next]) { box-shadow: inset 0 0 0 1px var(--ot-text); }
.otp-live .otp-cell-now { color: var(--ot-muted); font-weight: 600; }
@media (forced-colors: active) { .otp-live .otp-board-grid td[data-next], .otp-live .otp-board-grid td[data-now] { outline: 1px solid Highlight; } }
.otp-grid-box .otp-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
`;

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

/** The person's next pick on the board: null in an auction, or with none left. */
function nextCell(
  snapshot: DraftSnapshot,
  slot: number | null,
): { round: number; slot: number } | null {
  const { settings, slotToManagerId } = snapshot.context;
  if (settings.draftType === "auction" || slot === null) return null;
  const me = slotToManagerId[String(slot)];
  const pickNo = snapshot.turns.find((turn) => turn.managerId === me)?.nextPickNo;
  if (pickNo === null || pickNo === undefined) return null;
  return { round: Math.ceil(pickNo / settings.teams), slot: columnOf(pickNo, settings) };
}

/** The round a board without a pick on the clock opens on: a draft that has paused, where it
 * stopped; one that is over, or an auction, at the top. */
function opensAt({ status, picks, context }: DraftSnapshot): number {
  if (status === "complete" || context.settings.draftType === "auction") return 1;
  const made = picks.filter((pick) => !pick.isKeeper);
  return made.reduce((last, pick) => Math.max(last, pick.round), 1);
}

/** Drawn once for each board, not again at every tick of the clock above it: the same
 * drawing given back leaves its few hundred cells alone. */
export function LiveGrid(props: {
  readonly snapshot: DraftSnapshot;
  readonly slot: number | null;
}): JSX.Element {
  const { snapshot, slot } = props;
  return useMemo(() => <Grid snapshot={snapshot} slot={slot} />, [snapshot, slot]);
}

function Grid(props: {
  readonly snapshot: DraftSnapshot;
  readonly slot: number | null;
}): JSX.Element {
  const { snapshot, slot } = props;
  const { context } = snapshot;
  const auction = context.settings.draftType === "auction";
  const named = new Map(teamChoices(snapshot).map((team) => [team.slot, team.name]));
  const teams: BoardTeam[] = Array.from({ length: context.settings.teams }, (_, i) => ({
    slot: i + 1,
    name: named.get(i + 1) ?? `Team ${i + 1}`,
  }));
  const up = snapshot.status === "drafting" && !auction ? snapshot.onTheClock : null;
  const traded = (pick: DraftPick) => {
    const owner = context.slotToManagerId[String(pick.draftSlot)];
    if (auction || owner === undefined || owner === pick.manager.platformId) return null;
    const theirs = pick.manager.draftSlot;
    return {
      name: (theirs === null ? undefined : named.get(theirs)) ?? "another team",
      mine: theirs !== null && theirs === slot,
    };
  };
  return (
    <>
      <style>{LIVE_CSS}</style>
      <DraftGrid
        teams={teams}
        rounds={context.settings.rounds}
        slot={slot}
        clock={up}
        auction={auction}
        picks={snapshot.picks}
        traded={traded}
        live={{ next: nextCell(snapshot, slot), opensAt: opensAt(snapshot) }}
      />
    </>
  );
}
