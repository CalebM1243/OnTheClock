/** What the page around the panel needs from the panel's live channel (the whole board, the
 * report, the bid it advises), "Finish for me", and the finished draft kept for later. */
import { useCallback, useEffect, useRef, useState } from "preact/hooks";

import type { AvailabilityReport, DraftReport, DraftSnapshot } from "../core/api.gen";
import { listChance } from "../core/my-list";
import { bareId } from "../core/player-id";
import type { DraftState } from "../core/state";
import type { PanelView } from "../core/view";
import type { TextStore } from "../dashboard/remembered";
import { advisedPlayer } from "./Advised";
import { useAlone, type Alone, type Top } from "./alone";
import { advisedBid, type Mode } from "./Autopilot";
import type { Sender } from "./Board";
import type { PracticeState } from "./load";
import {
  freshLast,
  loadLast,
  loadPast,
  finishedBoard,
  pastOf,
  rememberPast,
  saveLast,
  type PastDraft,
} from "./past-list";

export interface Told {
  readonly snapshot: DraftSnapshot | null;
  readonly report: DraftReport | null;
  /** The server said why there is no report. */
  readonly noReport: boolean;
  /** The most the panel says to bid on the player up (0: let him go). */
  readonly bid: number | null;
  /** The panel's first choice for the person's turn in a snake draft. */
  readonly top: Top | null;
  /** What the panel says of the player up, for the page's own line about him. */
  readonly onBlock?: { readonly playerId: string; readonly words: string } | null;
  /** The last chances worked out, kept until the next ones; null before the first. */
  readonly chances?: Chances | null;
  /** The panel's channel to the server is open. */
  readonly live?: boolean;
  /** The latest odds: whom the teams before the person are likely to take. */
  readonly odds?: AvailabilityReport | null;
}

/** Each player's chance to be there at one pick, and the board they are for. */
export interface Chances {
  /** The pick the chances are about ("9.02"). */
  readonly label: string;
  readonly picksMade: number;
  /** By bare player id. */
  readonly byId: ReadonlyMap<string, number>;
}

/** The chances in the panel's odds, when they are for the board as it is now. */
function chancesOf(odds: PanelView["odds"], picksMade: number, boardPicks: number | null) {
  const label = odds.showNext ? odds.nextLabel : odds.followingLabel;
  if (odds.status !== "ready" || !odds.fresh || label === null || boardPicks !== picksMade)
    return null;
  const byId = new Map<string, number>();
  for (const row of odds.rows) {
    const chance = listChance(row, odds.showNext);
    if (chance !== null) byId.set(bareId(row.playerId), chance);
  }
  return { label, picksMade, byId };
}

const NOTHING: Told = {
  snapshot: null,
  report: null,
  noReport: false,
  bid: null,
  top: null,
};

export interface Session {
  readonly told: Told;
  readonly tell: (told: Told) => void;
  readonly auto: {
    readonly on: boolean;
    readonly mode: Mode | null;
    readonly start: () => void;
    /** In an auction: pass on this player, and on every one out of reach after him. */
    readonly skip: () => void;
    /** The sale it was started at. */
    readonly from: number;
    /** The sales between which "Skip ahead" last passed, once it stopped by itself. */
    readonly skipped: { readonly from: number; readonly to: number } | null;
    /** `why`: said to the person; null when they stopped it themselves. */
    readonly stop: (why: string | null) => void;
    /** Skipping ahead has reached a player (or a turn) for the person. */
    readonly arrive: () => void;
  };
  readonly alone: Alone;
  /** Set when the next pick is made for the person as their time ran out: not their choice. */
  readonly given?: { current: boolean };
  readonly past: readonly PastDraft[];
  /** This draft as kept, once its report is in. */
  readonly result: PastDraft | null;
}

/** The panel's words on the player up ("" each: nobody is). */
function saidOf(view: PanelView): { readonly blockId: string; readonly words: string } {
  const said = view.advice.auction?.onBlock ?? null;
  if (said === null) return { blockId: "", words: "" };
  return { blockId: said.playerId, words: [said.headline, said.detail].filter(Boolean).join(". ") };
}

/** Passes on what the panel's channel says, only when it changed (the panel draws again
 * every second for its clock). */
export function Tell(props: {
  readonly view: PanelView;
  readonly state: DraftState;
  readonly draft: PracticeState;
  readonly onTell: (told: Told) => void;
}): null {
  const { state, onTell } = props;
  const snapshot = state.live?.snapshot ?? null;
  const report = state.draftReport?.report ?? null;
  const noReport = state.noDraftReport !== null;
  const live = state.connection.phase === "open";
  const bid = advisedBid(props.view, props.draft);
  const { blockId, words } = saidOf(props.view);
  const { picksMade, auction } = props.draft;
  const boardPicks = snapshot?.picksMade ?? null;
  const first = auction === null ? advisedPlayer(props.view, props.draft, boardPicks) : null;
  const { playerId = null, name = "" } = first ?? {};
  const chances = auction === null ? chancesOf(props.view.odds, picksMade, boardPicks) : null;
  // The view is made again every second: tell only when the figures themselves change.
  const figures =
    chances === null ? "" : JSON.stringify([chances.label, picksMade, [...chances.byId]]);
  useEffect(() => {
    const top = playerId === null ? null : { picksMade, playerId, name };
    const onBlock = blockId === "" ? null : { playerId: blockId, words };
    onTell({ snapshot, report, noReport, bid, top, onBlock, chances, live, odds: state.report });
  }, [
    onTell,
    live,
    snapshot,
    report,
    noReport,
    bid,
    blockId,
    words,
    playerId,
    name,
    picksMade,
    figures,
    state.report,
  ]);
  return null;
}

export function useSession(storage: TextStore, draft: PracticeState, sender: Sender): Session {
  const [told, setTold] = useState(NOTHING);
  const tell = useCallback(
    (next: Told) => setTold((old) => ({ ...next, chances: next.chances ?? old.chances ?? null })),
    [],
  );
  const [mode, setMode] = useState<Mode | null>(null);
  const [started, setStarted] = useState(0);
  const [skipped, setSkipped] = useState<Session["auto"]["skipped"]>(null);
  const on = mode !== null;
  const [past, setPast] = useState(() => loadPast(storage));
  const { draftId, complete, byHand } = draft;
  const { problem, setProblem } = sender;
  useEffect(() => {
    if (complete || problem !== null) setMode(null);
  }, [complete, problem]);
  // The next draft starts with nothing heard and nobody at the wheel.
  useEffect(
    () => () => {
      setTold(NOTHING);
      setMode(null);
    },
    [draftId],
  );
  const given = useRef(false);
  const alone = useAlone(storage, draft, told.top, on, given);
  const mine = draft.mine.length;
  const [from, setFrom] = useState(0);
  useEffect(() => {
    // Picks taken back can't leave more "picked for you" than there are players.
    const before = mine < from ? loadLast(storage, draftId) : null;
    if (before !== null && before.helped > mine) saveLast(storage, { ...before, helped: mine });
    // Players that came while it ran were picked for the person.
    if (on && mine > from) {
      const last = loadLast(storage, draftId) ?? freshLast(draftId);
      saveLast(storage, { ...last, helped: last.helped + mine - from });
    }
    setFrom(mine);
  }, [mine, on]);
  const { report } = told;
  useEffect(() => {
    if (!complete || byHand || report?.draftId !== draftId) return;
    const own = report.teams.find((team) => team.managerId === draft.managerId);
    if (own === undefined) return;
    const board = finishedBoard(draft, told.snapshot);
    const kept = pastOf(draft, own, loadLast(storage, draftId), Date.now(), board);
    setPast(rememberPast(storage, kept));
    // The board's last picks can arrive after the report: then it is kept again, with them.
  }, [report, complete, draftId, told.snapshot?.picks.length]);
  const stop = useCallback(
    (why: string | null) => {
      setMode(null);
      if (why !== null) setProblem(why);
    },
    [setProblem],
  );
  const run = (next: Mode): void => {
    setProblem(null);
    setStarted(draft.picksMade);
    setSkipped(null);
    setMode(next);
  };
  return {
    told,
    tell,
    auto: {
      on,
      mode,
      from: started,
      skipped,
      start: () => run("finish"),
      skip: () => run("skip"),
      stop,
      arrive: () => {
        setMode(null);
        setSkipped({ from: started, to: draft.picksMade });
      },
    },
    alone,
    given,
    past,
    result: past.find((d) => d.draftId === draftId) ?? null,
  };
}
