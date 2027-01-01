/**
 * The parts of the League page that load on their own (site/later.tsx): each page under More
 * (more-pages.ts), the page of all leagues, the start page and the list "Switch league" opens.
 */
import type { JSX } from "preact";

import { part } from "../site/later";
import { PageTitle } from "../site/PageTitle";
import { WHAT } from "../site/league-what-rows";
import { Loading } from "./Loading";
import type { AllLeaguesProps } from "./AllLeagues";
import { ClosedTab } from "./ClosedTab";
import { EspnPageGate } from "./DraftGate";
import { LEAGUES_LABEL } from "./league-count";
import type { ChooserProps } from "./LeagueChooser";
import type { LeagueSheetProps } from "./LeagueSheet";
import { MoreHome } from "./more-home";
import { OffSeasonContext, SEASON_OVER } from "./off-season";
import type { MoreId } from "./more-meta";
import type { LeagueTab, TabProps } from "./types";

/** The list of page scripts and the styles they share: small, and no page's code. */
const shared = part(
  "more-shared",
  () => import("./more-pages"),
  (module) => module.MORE_CSS,
);

/** A page's code, once its styles are in too, so it is never drawn without them. */
const pagePart = (page: MoreId) =>
  part<LeagueTab>(
    `more-${page}`,
    async () => {
      const load = (await shared.load()).PAGE_CODE[page];
      if (load === undefined) throw new Error(`no code for ${page}`);
      return load();
    },
    () => "",
  );
const pages = new Map<MoreId, ReturnType<typeof pagePart>>();

function codeOf(page: MoreId): ReturnType<typeof pagePart> {
  let code = pages.get(page);
  if (code === undefined) pages.set(page, (code = pagePart(page)));
  return code;
}

/** Fetches one page under More. */
export const loadMorePage = (page: MoreId): Promise<LeagueTab> => codeOf(page).load();

/** One page under More: a loading line until its code is here, then the page itself. */
export function MorePage(props: TabProps & { readonly page: MoreId }): JSX.Element {
  const { page, ...shared } = props;
  const it = codeOf(page).useIt(WHAT[page] ?? "this page");
  // Called, not mounted: pages that share a component keep its state between them.
  if (it.here === null) return it.wait;
  // A finished season closes a page as it closes Lineup, with the way to Off-season.
  const closed = (): JSX.Element => <ClosedTab {...shared} tab={page} message={SEASON_OVER} />;
  const { panel } = it.here;
  const shown =
    shared.platform === "espn" ? (
      <EspnPageGate {...shared}>{() => panel(shared)}</EspnPageGate>
    ) : (
      panel(shared)
    );
  return (
    <MoreHome.Provider value={shared}>
      <OffSeasonContext.Provider value={closed}>{shown}</OffSeasonContext.Provider>
    </MoreHome.Provider>
  );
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

const start = part(
  "start",
  () => import("./StartPage"),
  () => "",
  <Loading shape="none">Opening the start page…</Loading>,
);
export const loadStartPage = start.load;

/** The page before a league is chosen: someone with a league here never fetches it. */
export function StartPageLater(props: ChooserProps): JSX.Element {
  const it = start.useIt("the start page");
  return it.here === null ? it.wait : <it.here.StartPage {...props} />;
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
