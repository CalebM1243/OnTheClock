/** The league page's shared props, and the shape of one tab in its registry (tabs.ts). */
import type { JSX } from "preact";

import type { TextStore } from "../dashboard/remembered";
import type { InstallOffer } from "./install";
import type { LeagueFetch, Platform } from "./load";
import type { PushBrowser } from "./phone-alerts";
import type { TabHistory } from "./tab-history";

export interface LeagueAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  readonly now: () => number;
  /** Calls `open` with the address a tapped alert asks for (`deep-link.ts`), now and
   * later; returns how to stop. */
  readonly links?: (open: (hash: string) => void) => () => void;
  /** The page's `#` part when it loaded: an alert's link is read before the first draw. */
  readonly startHash?: string;
  /** What this browser can do about phone alerts; absent where there is none. */
  readonly push?: PushBrowser;
  /** What this browser can do about keeping the site as an app; absent where nothing. */
  readonly install?: InstallOffer;
  /** Where the open tab is kept so Back and a reload work (`tab-history.ts`); absent
   * where there is no browser history. */
  readonly tabHistory?: TabHistory;
}

/** What every tab's panel is given. */
export interface TabProps extends LeagueAppProps {
  readonly token: string;
  readonly onKey: (key: string) => void;
  readonly platform: Platform;
  /** Open another tab by its id (the Lineup tab's way to the Waivers tab). */
  readonly onOpenTab?: (id: string) => void;
  /** The league's season is over: the first tab is then called "Off-season". */
  readonly onOffSeason?: () => void;
  /** The gate's state read: whether the league's season is over. */
  readonly onSeasonRead?: (over: boolean) => void;
  /** Whether the league shown still has to draft: the first tab is then "Your draft". */
  readonly onBeforeDraft?: (waiting: boolean) => void;
  /** What the first tab is called now, for a button that leads there. */
  readonly firstTab?: string;
  /** The ids of the tabs on screen, the first one included. */
  readonly tabRow?: readonly string[];
  /** Another league was chosen from inside a tab: read what is saved now. */
  readonly onLeagueChanged?: () => void;
}

/** One tab of /app/league/: its button and its panel. Add a tab by writing it in its own
 * file (with its CSS in its own styles file) and adding one line to `TABS` in tabs.ts. */
export interface LeagueTab {
  readonly id: string;
  /** The button's text. */
  readonly label: string;
  /** A shorter word for the button, where the row is tight. */
  readonly short?: string;
  /** Called as a function (not mounted as its own component), so two tabs returning
   * the same component keep its state when switching between them. */
  readonly panel: (props: TabProps) => JSX.Element;
  /** What the tab shows assumes head-to-head games, which a guillotine league has
   * none of: such a league gets a note instead. */
  readonly needsOpponents?: boolean;
  /** The tab's own styles, added to the page after the shared ones. */
  readonly css?: string;
}
