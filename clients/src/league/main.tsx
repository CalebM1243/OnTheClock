/** The waiver page: glue between the browser and `LeagueApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { STATS_CSS } from "../stats/styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { LeagueApp } from "./LeagueApp";
import { splitBoth } from "./both";
import { pageLinks, parseDeepLink } from "./deep-link";
import { installOffer } from "./install";
import { loadTabs, openingCode } from "./later-tabs";
import { takeCarry } from "./iphone-carry";
import { tabLeague, wasReloaded } from "./page-league";
import { pushBrowser } from "./phone-alerts";
import { browserTabHistory } from "./tab-history";
import { START_CSS } from "./start.styles";
import { AROUND_CSS } from "./AroundLeague";
import { GAME_CSS } from "./GameRows";
import { LEAGUE_CSS } from "./styles";
import { tabsCss } from "./tabs";
import { mountPage } from "../site/Guard";
import { takeReturn } from "../site/return-tab";
import { browserStore } from "../site/browser-store";

/** Late enough to leave the line to the first answers, early enough for the first tap. */
const TABS_AFTER_MS = 1000;

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS + STATS_CSS + LEAGUE_CSS + START_CSS + GAME_CSS + AROUND_CSS + tabsCss();
  // The More pages put their styles here when they load, ahead of the site's menu styles.
  const morePages = document.createElement("style");
  morePages.dataset.later = "more";
  const nav = document.createElement("style");
  nav.textContent = SITE_NAV_CSS;
  document.head.append(style, morePages, nav);
  // Back from signing in: the tab that was open when the sign-in card came up.
  takeReturn(window);
  const links = pageLinks(window, navigator.serviceWorker);
  const push = pushBrowser(window);
  // An iPhone's home-screen app starts with cookies but no storage: take up the league.
  takeCarry(document, browserStore(), (navigator as { standalone?: boolean }).standalone);
  const tabHistory = browserTabHistory(window);
  const page = (
    <LeagueApp
      serverUrl={location.origin}
      storage={tabLeague(window, browserStore(), wasReloaded)}
      fetch={fetchEarly}
      now={() => Date.now()}
      links={links}
      startHash={location.hash}
      push={push}
      install={installOffer(window)}
      tabHistory={tabHistory}
    />
  );
  const opensOn = parseDeepLink(location.hash)?.tab ?? splitBoth(tabHistory.current() ?? "").tab;
  void openingCode(opensOn).then(() => {
    mountPage(page, host);
    // The other tabs' code follows once the page is up, so a tap on one finds it here.
    setTimeout(() => void loadTabs(), TABS_AFTER_MS);
  });
}
