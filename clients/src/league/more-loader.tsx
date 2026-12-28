/**
 * The parts of the League page that load on their own (site/later.tsx): the pages under More
 * (more-pages.ts), the page of all leagues and the list "Switch league" opens.
 */
import type { JSX } from "preact";

import { part } from "../site/later";
import { PageTitle } from "../site/PageTitle";
import { Loading } from "./Loading";
import type { AllLeaguesProps } from "./AllLeagues";
import { LEAGUES_LABEL } from "./league-count";
import type { LeagueSheetProps } from "./LeagueSheet";
import { MoreHome } from "./more-home";
import type { MoreId } from "./more-meta";
import type { LeagueTab, TabProps } from "./types";

type Pages = Readonly<Record<MoreId, LeagueTab>>;

const more = part<Pages>(
  "more",
  () => import("./more-pages").then((module) => module.PAGES),
  (pages) =>
    Object.values(pages)
      .map((page) => page.css ?? "")
      .join(""),
);
export const loadMorePages = more.load;

/** Each page as it reads after "We couldn't load ". */
const WHAT: Record<MoreId, string> = {
  nfl: "NFL games",
  allowed: "what defenses give up",
  players: "the players",
  who: "who's left",
  rules: "the league's rules",
  roster: "your dynasty roster",
  standings: "the standings",
  weeks: "the weeks ahead",
  odds: "playoff odds",
  power: "power rankings",
  luck: "the luck page",
  rivalries: "rivalries",
  history: "league history",
  records: "the record book",
  claims: "the waiver results",
  built: "how teams were built",
  prizes: "the prizes",
  moves: "trades and pickups",
  whatif: "the what if page",
  regret: "lineup regret",
  recap: "the season recap",
  story: "the week recap",
  managers: "the managers page",
  draft: "draft vs reality",
};

/** One page under More: a loading line until its code is here, then the page itself. */
export function MorePage(props: TabProps & { readonly page: MoreId }): JSX.Element {
  const { page, ...shared } = props;
  const it = more.useIt(WHAT[page]);
  // Called, not mounted: pages that share a component keep its state between them.
  if (it.here === null) return it.wait;
  return <MoreHome.Provider value={shared}>{it.here[page].panel(shared)}</MoreHome.Provider>;
}

const allLeagues = part(
  "leagues",
  () => import("./AllLeagues"),
  (module) => module.ALL_LEAGUES_CSS,
  <Loading shape="rows">Finding your leagues…</Loading>,
);
export const loadAllLeagues = allLeagues.load;

/** Read everything again. Where the page of all leagues never loaded, nothing is kept. */
export const forgetAllLeagues = (): void => allLeagues.ifLoaded()?.forgetWeeks();

/** The page of all leagues, for someone in two or more. Its title stands from the start: the
 * first screen already showed it. */
export function AllLeaguesPage(props: AllLeaguesProps): JSX.Element {
  const it = allLeagues.useIt("your leagues");
  if (it.here !== null) return <it.here.AllLeagues {...props} />;
  return (
    <div class="ola">
      <PageTitle>{LEAGUES_LABEL}</PageTitle>
      {it.wait}
    </div>
  );
}

const sheet = part(
  "sheet",
  () => import("./LeagueSheet"),
  () => "", // in the list itself
);
export const loadLeagueSheet = sheet.load;

/** What "Switch league" opens over the page: every league in one list, and "Add a league". */
export function LeagueSheetLater(props: LeagueSheetProps): JSX.Element {
  const it = sheet.useIt("your leagues");
  if (it.here !== null) return <it.here.LeagueSheet {...props} />;
  return (
    <div id="otl-chooser" class="ots-card">
      {it.wait}
    </div>
  );
}
