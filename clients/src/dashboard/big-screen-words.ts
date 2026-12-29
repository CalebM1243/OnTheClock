/** What the big screen says across its top, from the draft as it stands: public facts only,
 * nothing of the person's (no column of theirs, no advice, no "you"). */
import type { DraftSnapshot } from "../core/api.gen";
import { clockText, managerName } from "../core/format";
import { aheadOfSleeper, type DraftState } from "../core/state";
import { estimateSecondsLeft, liveBlock, sheetOption } from "../core/view";
import { columnOf } from "./pick-order";

export interface Strip {
  readonly label: string | null;
  /** The large words: the team on the clock, the player up, or what has happened. */
  readonly name: string;
  /** Time left, "" when it isn't known. */
  readonly time: string;
  /** Two short lines at the right: where the draft is, and who is next. */
  readonly side: readonly string[];
}

/** The team's name by its manager, or by its column. */
export function teamName(snapshot: DraftSnapshot, managerId: string | undefined, slot: number) {
  const manager = snapshot.context.managers.find((each) => each.platformId === managerId);
  return managerName(manager, slot);
}

/** Whose a pick is: its column's manager, or who traded for it. */
export function pickerAt(snapshot: DraftSnapshot, pickNo: number): string {
  const { settings, slotToManagerId, tradedPicks } = snapshot.context;
  const column = columnOf(pickNo, settings);
  const round = Math.ceil(pickNo / settings.teams);
  const original = slotToManagerId[String(column)];
  const traded = tradedPicks.find((t) => t.round === round && t.originalManagerId === original);
  return teamName(snapshot, traded?.ownerManagerId ?? original, column);
}

/** The next pick after the one on the clock (keepers already hold some), and whose it is. */
export function nextPicker(snapshot: DraftSnapshot): string | null {
  const up = snapshot.onTheClock;
  if (up === null) return null;
  const { teams, rounds } = snapshot.context.settings;
  const made = new Set(snapshot.picks.map((pick) => pick.pickNo));
  let pickNo = up.pickNo + 1;
  while (made.has(pickNo)) pickNo += 1;
  return pickNo > teams * rounds ? null : pickerAt(snapshot, pickNo);
}

/** Said instead of anything live: a draft not begun, paused or over. */
function still(snapshot: DraftSnapshot): Strip | null {
  const up = snapshot.onTheClock;
  const side = up === null ? [] : [`Round ${up.round}, pick ${up.roundPick}`];
  const words = { complete: "The draft is over", paused: "Draft paused", pre_draft: "" };
  if (snapshot.status === "drafting") return null;
  const name = words[snapshot.status] || "The draft hasn't started";
  return { label: null, name, time: "", side: snapshot.status === "complete" ? [] : side };
}

function snakeStrip(snapshot: DraftSnapshot, sleeperNow: number): Strip {
  const up = snapshot.onTheClock;
  if (up === null) return { label: null, name: "Waiting for the next pick", time: "", side: [] };
  const left = estimateSecondsLeft(snapshot, sleeperNow);
  const next = nextPicker(snapshot);
  const where = `Round ${up.round}, pick ${up.roundPick}`;
  return {
    label: "On the clock",
    name: teamName(snapshot, up.managerId, up.slot),
    time: left === null ? "" : clockText(left),
    side: next === null ? [where] : [where, `Next: ${next}`],
  };
}

/** An auction: who is up, the high bid and who has it; between players, who chooses. */
function auctionStrip(state: DraftState, snapshot: DraftSnapshot, sleeperNow: number): Strip {
  const teamAt = (slot: number): string =>
    teamName(snapshot, snapshot.context.slotToManagerId[String(slot)], slot);
  const block = liveBlock(state.block, snapshot, sleeperNow);
  if (block === null) {
    const slot = state.block?.block === null ? (state.block.nominatingSlot ?? null) : null;
    const name = slot === null ? "Waiting for the next player" : teamAt(slot);
    return { label: slot === null ? null : "Choosing a player", name, time: "", side: [] };
  }
  const sheet = state.advice?.advice.auction ?? null;
  const player = sheet === null ? null : sheetOption(sheet, block.playerId);
  const bidder = block.bidderSlot === null ? [] : [teamAt(block.bidderSlot)];
  const left = block.endsAt === null ? null : Math.ceil((block.endsAt - sleeperNow) / 1000);
  return {
    label: "Up for bids",
    name: player?.name ?? "The next player",
    time: left === null ? "" : clockText(Math.max(0, left)),
    side: [`High bid $${block.bid}`, ...bidder],
  };
}

export function strip(state: DraftState, snapshot: DraftSnapshot, nowMs: number): Strip {
  const sleeperNow = nowMs - aheadOfSleeper(state);
  const quiet = still(snapshot);
  if (quiet !== null) return quiet;
  return snapshot.context.settings.draftType === "auction"
    ? auctionStrip(state, snapshot, sleeperNow)
    : snakeStrip(snapshot, sleeperNow);
}

/** True while the page has lost the draft: what it shows is the last it heard. */
export function lost(state: DraftState): boolean {
  const { connection, live } = state;
  if (live?.snapshot.status === "complete") return false;
  if (live?.feed === "stopped" || live?.snapshot.stale === true) return true;
  return connection.phase !== "open";
}
