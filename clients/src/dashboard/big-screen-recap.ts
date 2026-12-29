/** The big screen's round summary and closing screen, from the draft's public picks. */
import type { DraftPick, DraftSnapshot } from "../core/api.gen";
import type { Recap, TeamStart, TvPick } from "../site/tv-round";
import { pickerAt, teamName } from "./big-screen-words";

const NEXT_SHOWN = 3;

export function tvPick(snapshot: DraftSnapshot, pick: DraftPick): TvPick {
  const { playerKey, name, position, nflTeam } = pick.player;
  const slot = pick.manager.draftSlot ?? pick.draftSlot;
  return {
    no: pick.pickNo,
    team: teamName(snapshot, pick.manager.platformId, slot),
    id: playerKey,
    name,
    position,
    club: nflTeam,
  };
}

/** The round the newest pick finished, or null. An auction has none. */
export function doneRound(snapshot: DraftSnapshot): number | null {
  const { draftType, teams } = snapshot.context.settings;
  if (draftType === "auction") return null;
  const made = snapshot.picks.filter((pick) => !pick.isKeeper);
  const newest = [...made].sort((a, b) => b.pickNo - a.pickNo)[0];
  if (newest === undefined) return null;
  const inRound = snapshot.picks.filter((pick) => pick.round === newest.round);
  return inRound.length >= teams ? newest.round : null;
}

/** What names the screen now due: a finished round, the finished draft, or none. */
export function dueKey(snapshot: DraftSnapshot): string | null {
  if (snapshot.status === "complete") return "end";
  const round = doneRound(snapshot);
  return round === null ? null : `round ${round}`;
}

export function recapOf(snapshot: DraftSnapshot, round: number): Recap {
  const { teams, rounds } = snapshot.context.settings;
  const made = new Set(snapshot.picks.map((pick) => pick.pickNo));
  const next: string[] = [];
  for (let n = round * teams + 1; n <= teams * rounds && next.length < NEXT_SHOWN; n += 1) {
    if (!made.has(n)) next.push(pickerAt(snapshot, n));
  }
  const picks = snapshot.picks
    .filter((pick) => pick.round === round)
    .sort((a, b) => a.pickNo - b.pickNo)
    .map((pick) => tvPick(snapshot, pick));
  return { round, picks, next };
}

/** Every team's first three picks. */
export function startsOf(snapshot: DraftSnapshot): TeamStart[] {
  const { settings, slotToManagerId } = snapshot.context;
  const inOrder = [...snapshot.picks].sort((a, b) => a.pickNo - b.pickNo);
  return Array.from({ length: settings.teams }, (_, at) => {
    const id = slotToManagerId[String(at + 1)];
    const theirs = inOrder.filter((pick) => pick.manager.platformId === id).slice(0, 3);
    return {
      name: teamName(snapshot, id, at + 1),
      picks: theirs.map((pick) => tvPick(snapshot, pick)),
    };
  });
}
