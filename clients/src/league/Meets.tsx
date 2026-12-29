/**
 * Whom a player's club plays in the week shown, in his row (issue #2947): "vs DAL" at home,
 * "at DAL" away, and after it how much that defense has given up to his position, as "What
 * defenses give up" has it. It describes games played: it never says start or sit, and it
 * changes no number and no order.
 */
import type { ComponentChildren, JSX } from "preact";
import { createContext } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { MeetsOut } from "../core/api.gen";
import type { LeagueFetch, Platform } from "./load";
import { askPosition } from "./allowed-ask";

/** The league whose defenses the rows are marked by. */
export interface MeetsLeague {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
}

export interface Defenses {
  readonly league: MeetsLeague;
  /** The week the rows show. */
  readonly week: number;
  /** Opens "What defenses give up" at a position; absent where the page can't. */
  readonly open: ((position: string) => void) | undefined;
}

export const Around = createContext<Defenses | null>(null);

/** Lets the rows inside it be marked. */
export function DefensesFor(props: {
  readonly league: MeetsLeague;
  readonly week: number;
  readonly onOpenTab?: ((id: string) => void) | undefined;
  readonly children: ComponentChildren;
}): JSX.Element {
  const { league, week, onOpenTab } = props;
  const open =
    onOpenTab === undefined
      ? undefined
      : (position: string): void => {
          askPosition(position);
          onOpenTab("allowed");
        };
  return <Around.Provider value={{ league, week, open }}>{props.children}</Around.Provider>;
}

type Mark = typeof import("./MeetsMark");
let code: Mark | null = null;

/** The mark, fetched after the row is drawn: the row stands without it. */
function Defense(props: {
  readonly position: string | null | undefined;
  readonly opponent: string;
}): JSX.Element | null {
  const [loaded, setLoaded] = useState<Mark | null>(code);
  useEffect(() => {
    if (loaded !== null) return;
    let live = true;
    void import("./MeetsMark").then(
      (module) => {
        code = module;
        if (live) setLoaded(module);
      },
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, []);
  return loaded === null ? null : <loaded.default {...props} />;
}

interface Meeting {
  readonly team?: string | null;
  readonly position?: string | null;
  readonly meets?: MeetsOut | undefined;
}

/** "at DAL ▲3rd", to stand where his own club stood (its logo is beside his picture);
 * `undefined` when there is no game to name, so his club stands as before. */
export function meetsOf(player: Meeting): JSX.Element | undefined {
  const { meets, team, position } = player;
  if (meets === undefined) return undefined;
  return (
    <span class="otm">
      {team && <span class="ot-sr">{team}, </span>}
      <span>
        {meets.home ? "vs" : "at"} {meets.opponent}
      </span>
      <Defense position={position} opponent={meets.opponent} />
    </span>
  );
}
