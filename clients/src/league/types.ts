/** The league page's shared props, and the shape of one tab in its registry (tabs.ts). */
import type { JSX } from "preact";

import type { TextStore } from "../dashboard/remembered";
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
  /** What this browser can do about phone alerts; absent where there is none. */
  readonly push?: PushBrowser;
  /** Where the open tab is kept so Back and a reload work (`tab-history.ts`); absent
   * where there is no browser history. */
  readonly tabHistory?: TabHistory;
}

/** What every tab's panel is given. */
export interface TabProps extends LeagueAppProps {
  readonly token: string;
  readonly onKey: (key: string) => void;
  readonly platform: Platform;
  /** Opens another tab by its id (a row on "This week" opens the tab it came from). */
  readonly onOpen?: (id: string) => void;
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
