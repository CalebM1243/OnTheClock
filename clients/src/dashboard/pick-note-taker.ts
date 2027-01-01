/** Notes each of your turns while a draft is followed (issue #2466); pick-notes.ts keeps
 * the notes. */
import type { DraftSnapshot, RosterEntry } from "../core/api.gen";
import type { DraftState } from "../core/state";
import { buildView, type PanelView } from "../core/view";
import { loadPickNotes, savePickNotes, type DraftNotes, type PickNote } from "./pick-notes";
import type { TextStore } from "./remembered";

/** The best pick on screen now, if it is your turn and the answer is final. */
function onScreen(view: PanelView, snapshot: DraftSnapshot): PickNote | null {
  const { advice, clock } = view;
  const up = snapshot.onTheClock;
  if (clock?.mode !== "mine" || up === null || view.boardBehind) return null;
  if (!advice.fresh || advice.pending !== null || advice.connectionLost) return null;
  const { best } = advice;
  if (best === null || advice.auction !== null) return null;
  return {
    pickNo: up.pickNo,
    round: up.round,
    ours: { id: best.playerId, name: best.name },
    tossUp: best.tossUp !== null,
  };
}

/** A note brought up to the board: what you took and when our player went; null once the
 * pick was undone, or passed without being yours. */
function settled(
  note: PickNote,
  mine: ReadonlyMap<number, RosterEntry>,
  snapshot: DraftSnapshot,
): PickNote | null {
  const entry = mine.get(note.pickNo);
  if (entry === undefined) {
    const waiting = note.took === undefined && snapshot.picksMade < note.pickNo;
    return waiting ? note : null;
  }
  const took = { id: entry.player.playerKey, name: entry.player.name };
  const gone = snapshot.picks.find(
    (pick) => pick.pickNo > note.pickNo && pick.player.playerKey === note.ours.id,
  );
  const base = { pickNo: note.pickNo, round: note.round, ours: note.ours, tossUp: note.tossUp };
  return gone === undefined
    ? { ...base, took }
    : { ...base, took, went: gone.pickNo - note.pickNo };
}

export function takenNotes(
  before: DraftNotes,
  view: PanelView,
  snapshot: DraftSnapshot,
  managerId: string,
): DraftNotes {
  const team = snapshot.teams.find((t) => t.managerId === managerId);
  const mine = new Map(
    (team?.entries ?? []).flatMap((entry) =>
      entry.pickNo === null || entry.isKeeper ? [] : [[entry.pickNo, entry] as const],
    ),
  );
  const shown = onScreen(view, snapshot);
  const picks = [
    ...before.picks.filter((note) => note.pickNo !== shown?.pickNo),
    ...(shown === null ? [] : [shown]),
  ]
    .flatMap((note) => settled(note, mine, snapshot) ?? [])
    .sort((a, b) => a.pickNo - b.pickNo);
  return { draftId: before.draftId, made: mine.size, picks };
}

/** Bring the followed draft's notes up to date. */
export function noteMyPicks(
  storage: TextStore,
  state: DraftState,
  draftId: string,
  slot: number | null,
): void {
  const snapshot = state.live?.snapshot;
  if (snapshot === undefined || snapshot.context.draftId !== draftId || slot === null) return;
  const managerId = snapshot.context.slotToManagerId[String(slot)];
  if (managerId === undefined) return;
  const before = loadPickNotes(storage, draftId) ?? { draftId, made: 0, picks: [] };
  const after = takenNotes(before, buildView(state, slot, Date.now()), snapshot, managerId);
  if (after.picks.length > 0 || before.picks.length > 0) savePickNotes(storage, after);
}
