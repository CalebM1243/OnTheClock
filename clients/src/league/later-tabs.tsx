/** This week, Lineup, Waivers and Trades: their buttons and styles, with each page's code in a
 * script of its own. A visit loads and waits for the one it opens on (`openingCode`) while the
 * drawn first screen stands; the others follow once the page is up (main.tsx). What they share
 * is in files of its own (lineup-words.tsx, waiver-words.tsx): an import of a tab itself would
 * bring it back into every visit. */
import type { JSX } from "preact";
import { FIND_CSS } from "./find.styles";

import { part } from "../site/later";
import { ANALYZER_CSS } from "./analyzer.styles";
import { LINEUP_CSS } from "./lineup.styles";
import { Loading } from "./Loading";
import { FIX_CSS } from "./fix-row.styles";
import { MARKED_CSS } from "./marked.styles";
import type { LeagueTab, TabProps } from "./types";
import { WAIVERS_CSS } from "./waivers.styles";
import { WEEK_CSS } from "./week.styles";
import { loadStartPage } from "./more-loader";

type Page = LeagueTab["panel"];
type TabId = "week" | "lineup" | "waivers" | "trade";

/** A tab whose page is brought by `bring`; `what` as it reads after "We couldn't load ". */
function laterTab(tab: Omit<LeagueTab, "panel">, what: string, bring: () => Promise<Page>) {
  const code = part(tab.id, bring, () => "", <Loading shape="tab">{`Opening ${what}…`}</Loading>);
  function Later(props: TabProps): JSX.Element {
    const it = code.useIt(what);
    // Called, not mounted, as every tab is.
    return it.here === null ? it.wait : it.here(props);
  }
  return { load: code.load, tab: { ...tab, panel: (props) => <Later {...props} /> } as LeagueTab };
}

const LATER = {
  week: laterTab({ id: "week", label: "This week", css: WEEK_CSS }, "this week", () =>
    import("./ThisWeek").then((module) => module.thisWeekPage),
  ),
  lineup: laterTab(
    { id: "lineup", label: "Lineup", css: `${MARKED_CSS}${LINEUP_CSS}` },
    "your lineup",
    () => import("./Lineup").then((module) => module.lineupPage),
  ),
  waivers: laterTab(
    { id: "waivers", label: "Waivers", css: `${MARKED_CSS}${WAIVERS_CSS}${FIND_CSS}${FIX_CSS}` },
    "your waivers",
    () => import("./Waivers").then((module) => module.waiversPage),
  ),
  trade: laterTab(
    { id: "trade", label: "Trades", css: ANALYZER_CSS, needsOpponents: true },
    "trades",
    () => import("./TradeAnalyzer").then((module) => module.tradePage),
  ),
} satisfies Record<TabId, unknown>;

export const thisWeekTab = LATER.week.tab;
export const lineupTab = LATER.lineup.tab;
export const waiversTab = LATER.waivers.tab;
export const tradeTab = LATER.trade.tab;

/** Fetches all four, so a tap on one finds its page here. A lost one is asked for again by
 * its tab. */
export async function loadTabs(): Promise<void> {
  await Promise.allSettled(Object.values(LATER).map((tab) => tab.load()));
}

/** Settles, never with an error, once what the page opens on can be drawn at once: the tab,
 * or with no league chosen (`start`) the start page. */
export async function openingCode(tab: string, start = false): Promise<void> {
  try {
    if (start) await loadStartPage();
    else if (tab in LATER) await LATER[tab as TabId].load();
  } catch {
    // The tab says so, with Try again.
  }
}
