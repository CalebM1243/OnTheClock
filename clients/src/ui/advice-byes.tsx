/** Bye weeks in the advice lists (issue #2804). The website reads the schedule; the
 * extension gives no list, so nothing here says anything there. */
import type { ComponentChildren, JSX } from "preact";
import { createContext } from "preact";
import { useContext } from "preact/hooks";

import { byeOf } from "../core/byes";
import type { BestPick, PanelView } from "../core/view";
import { ByesContext } from "./MyTeam";

interface AdviceByes {
  /** A club's week off; null where there is none to say. */
  readonly week: (club: string | null) => number | null;
  /** The person's starters at this player's position who are off the same week. */
  readonly sameWeek: (player: Pick<BestPick, "position" | "nflTeam">) => readonly string[];
}

const Context = createContext<AdviceByes>({ week: () => null, sameWeek: () => [] });

export function AdviceByesProvider(props: {
  readonly view: PanelView;
  readonly children: ComponentChildren;
}): JSX.Element {
  const list = useContext(ByesContext);
  const { me, advice } = props.view;
  // A dynasty startup or rookie draft picks for more than this season.
  const said = me !== null && !me.rookie && advice.dynasty === null;
  const week = (club: string | null): number | null => (said ? byeOf(list, me.season, club) : null);
  const sameWeek: AdviceByes["sameWeek"] = (player) => {
    const off = week(player.nflTeam);
    // A team listed by position has no lineup, so nobody in it is known to start.
    if (off === null || me === null || me.sheet.byPosition) return [];
    return me.sheet.rows.flatMap((row) =>
      row.name !== null && row.position === player.position && week(row.nflTeam) === off
        ? [row.name]
        : [],
    );
  };
  return <Context.Provider value={{ week, sameWeek }}>{props.children}</Context.Provider>;
}

export function useAdviceByes(): AdviceByes {
  return useContext(Context);
}

/** "Bye 11", or nothing: a part of the line under a name. */
export function byeWords(week: number | null): string | null {
  return week === null ? null : `Bye ${week}`;
}
