/**
 * A fantasy team's disc that opens its view (issue #2042: every team's name opens that
 * team). Built like player/Tap.tsx: a page is wrapped in `TeamOpener`, a row draws
 * `TeamTap` where it drew `TeamDisc`, and the view (TeamSheet.tsx) is one extra script,
 * fetched at the first tap. Its answers are asked for once a visit, however many teams
 * are opened.
 */
import type { ComponentChildren, FunctionComponent, JSX } from "preact";
import { createContext } from "preact";
import { useContext, useEffect, useRef, useState } from "preact/hooks";

import { placeOf, type PlayerPlace } from "../player/load";
import { Icon } from "../site/Icon";
import { TeamDisc } from "../site/TeamDisc";
import { YOU } from "./names";
import type { TeamSheetProps } from "./TeamSheet";
import type { TabHistory } from "./tab-history";
import type { TabProps } from "./types";

export interface TeamPlaceProps extends Omit<PlayerPlace, "storage"> {
  readonly storage: TabProps["storage"];
  readonly now: () => number;
  /** The open tab: the view offers no button to where you already are. */
  readonly view: string;
  readonly onOpenTab: (id: string) => void;
  readonly tabHistory?: TabHistory | undefined;
}

interface TappedTeam {
  readonly team: number;
  readonly name: string;
  readonly from: HTMLElement;
  readonly leagueId: string;
}

type Open = (team: number, name: string, from: HTMLElement) => Promise<void>;
const OpenTeam = createContext<Open | null>(null);

/** Closes the open view, then runs `next`. */
export type Leave = (next: () => void) => void;

/** For a way out of a player's view that stands on a team's: the team's closes first, so
 * no history entry is left under the new tab. */
export function useLeaveTeam(onOpen: (id: string) => void): {
  readonly leave: { current: Leave | null };
  readonly open: (id: string) => void;
} {
  const leave = useRef<Leave | null>(null);
  const open = (id: string): void => {
    if (leave.current === null) onOpen(id);
    else leave.current(() => onOpen(id));
  };
  return { leave, open };
}

export function TeamTap(props: {
  readonly team: number;
  readonly name: string;
  readonly mine?: boolean | undefined;
  readonly size?: "s" | "m" | "l";
  /** Only the disc opens it: the rest of the row does something else. */
  readonly alone?: boolean;
  /** The disc the page draws itself (the matchup card's crest). */
  readonly disc?: JSX.Element;
}): JSX.Element {
  const { team, name, alone = false } = props;
  const open = useContext(OpenTeam);
  const [busy, setBusy] = useState(false);
  const disc = props.disc ?? (
    <TeamDisc team={team} name={name} mine={props.mine} size={props.size ?? "m"} />
  );
  if (open === null) return disc;
  const press = ({ currentTarget }: { readonly currentTarget: HTMLElement }): void => {
    setBusy(true);
    void open(team, name.replace(YOU, ""), currentTarget).then(() => setBusy(false));
  };
  return (
    <button
      type="button"
      class="ot-tap"
      data-alone={alone}
      data-team={team}
      aria-haspopup="dialog"
      aria-busy={busy}
      aria-label={`${name.replace(YOU, "")}, team details`}
      onClick={press}
    >
      {disc}
    </button>
  );
}

export function TeamOpener(
  props: TeamPlaceProps & {
    readonly leave: { current: Leave | null };
    readonly children: ComponentChildren;
  },
): JSX.Element {
  const { children, leave, ...place } = props;
  const [Sheet, setSheet] = useState<FunctionComponent<TeamSheetProps> | null>(null);
  const [tapped, setTapped] = useState<TappedTeam | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const answers = useRef(new Map<string, Promise<unknown>>());
  useEffect(() => setTapped(null), [place.view, place.platform]);
  const open: Open = async (team, name, from) => {
    setFailed(null);
    try {
      const [module, league] = await Promise.all([import("./TeamSheet"), placeOf(place)]);
      if (typeof league === "string") {
        setFailed(league);
        return;
      }
      setSheet(() => module.TeamSheet);
      setTapped({ team, name, from, leagueId: league.id });
    } catch {
      setFailed(`${name}'s details didn't load. Check your internet, then try again.`);
    }
  };
  return (
    <OpenTeam.Provider value={open}>
      {children}
      {failed !== null && (
        <div class="ot-tap-failed" role="alert">
          <p>{failed}</p>
          <button
            type="button"
            class="ot-tap-close"
            aria-label="Close"
            onClick={() => setFailed(null)}
          >
            <Icon name="x" />
          </button>
        </div>
      )}
      {Sheet !== null && tapped !== null && (
        <Sheet
          {...place}
          {...tapped}
          key={`${tapped.leagueId} ${tapped.team}`}
          answers={answers.current}
          leave={leave}
          onClose={() => setTapped(null)}
        />
      )}
    </OpenTeam.Provider>
  );
}
