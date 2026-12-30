/** What is picked on "Teams" (#3176). Kept by the builder, so it is still there when the
 * person comes back from the check. */
import { useState } from "preact/hooks";

import type { TradeTeamOut } from "../core/api.gen";

export type Side = "mine" | "theirs";

export interface TeamPicks {
  /** The team whose players are open; `null` with none. */
  readonly opened: string | null;
  readonly mine: ReadonlySet<string>;
  readonly theirs: ReadonlySet<string>;
  readonly picking: boolean;
  /** Said once: what was dropped, or why a player can't be picked. */
  readonly said: string;
  readonly open: (teamId: string | null, teams: readonly TradeTeamOut[]) => void;
  readonly start: () => void;
  /** `refused`: why nobody more can be picked, or `null`. */
  readonly toggle: (side: Side, playerId: string, max: number, refused: string | null) => void;
  readonly clear: () => void;
}

const NONE: ReadonlySet<string> = new Set();

interface State {
  readonly opened: string | null;
  /** Whose players `theirs` are. */
  readonly with: string | null;
  readonly mine: ReadonlySet<string>;
  readonly theirs: ReadonlySet<string>;
  readonly picking: boolean;
  readonly said: string;
}

const EMPTY: State = {
  opened: null,
  with: null,
  mine: NONE,
  theirs: NONE,
  picking: false,
  said: "",
};

/** Another team keeps yours and drops theirs, and says so. */
function opened(was: State, teamId: string | null, teams: readonly TradeTeamOut[]): State {
  const team = teams.find((t) => t.teamId === teamId);
  if (team === undefined || team.mine || team.teamId === was.with) {
    return { ...was, opened: teamId, said: "" };
  }
  const before = teams.find((t) => t.teamId === was.with);
  const said =
    was.theirs.size === 0 || before === undefined
      ? ""
      : `Your picks are kept. The ones from ${before.label} were dropped.`;
  return { ...was, opened: teamId, with: team.teamId, theirs: NONE, said };
}

function toggled(
  was: State,
  side: Side,
  playerId: string,
  max: number,
  refused: string | null,
): State {
  const ids = new Set(was[side]);
  if (ids.delete(playerId)) return { ...was, [side]: ids, said: "" };
  const why = refused ?? (ids.size >= max ? `At most ${max} players a side.` : null);
  if (why !== null) return { ...was, picking: true, said: why };
  ids.add(playerId);
  return { ...was, [side]: ids, picking: true, said: "" };
}

export function useTeamPicks(): TeamPicks {
  const [state, set] = useState<State>(EMPTY);
  return {
    ...state,
    open: (teamId, teams) => set((was) => opened(was, teamId, teams)),
    start: () => set((was) => ({ ...was, picking: true })),
    toggle: (side, id, max, refused) => set((was) => toggled(was, side, id, max, refused)),
    clear: () => set((was) => ({ ...EMPTY, opened: was.opened, with: was.with })),
  };
}
