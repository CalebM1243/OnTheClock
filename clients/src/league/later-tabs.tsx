/** The Lineup, Waivers and Trades tabs: their buttons and styles, with each page's code in a
 * script of its own. The page opens on This week without them; they follow once it is up
 * (main.tsx), and a visit that opens on one of them waits for its code (`openingCode`) while
 * the drawn first screen stands. What This week shares with them is in lineup-words.tsx and
 * waiver-words.tsx: an import of the tab itself would bring it back into the first load. */
import type { JSX } from "preact";
import { FIND_CSS } from "./find.styles";

import { part } from "../site/later";
import { ANALYZER_CSS } from "./analyzer.styles";
import { LINEUP_CSS } from "./lineup.styles";
import { Loading } from "./Loading";
import { MARKED_CSS } from "./marked.styles";
import type { LeagueTab, TabProps } from "./types";
import { WAIVERS_CSS } from "./waivers.styles";

type Page = LeagueTab["panel"];
type TabId = "lineup" | "waivers" | "trade";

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
  lineup: laterTab(
    { id: "lineup", label: "Lineup", css: `${MARKED_CSS}${LINEUP_CSS}` },
    "your lineup",
    () => import("./Lineup").then((module) => module.lineupPage),
  ),
  waivers: laterTab(
    { id: "waivers", label: "Waivers", css: `${MARKED_CSS}${WAIVERS_CSS}${FIND_CSS}` },
    "your waivers",
    () => import("./Waivers").then((module) => module.waiversPage),
  ),
  trade: laterTab(
    { id: "trade", label: "Trades", css: ANALYZER_CSS, needsOpponents: true },
    "trades",
    () => import("./TradeAnalyzer").then((module) => module.tradePage),
  ),
} satisfies Record<TabId, unknown>;

export const lineupTab = LATER.lineup.tab;
export const waiversTab = LATER.waivers.tab;
export const tradeTab = LATER.trade.tab;

/** Fetches all three, so a tap on one finds its page here. A lost one is asked for again by
 * its tab. */
export async function loadTabs(): Promise<void> {
  await Promise.allSettled(Object.values(LATER).map((tab) => tab.load()));
}

/** Settles, never with an error, once the tab the page opens on can be drawn at once. */
export async function openingCode(tab: string | null | undefined): Promise<void> {
  try {
    if (tab !== null && tab !== undefined && tab in LATER) await LATER[tab as TabId].load();
  } catch {
    // The tab says so, with Try again.
  }
}
