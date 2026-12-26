/** The waiver page: glue between the browser and `LeagueApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { STATS_CSS } from "../stats/styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { LeagueApp } from "./LeagueApp";
import { pageLinks } from "./deep-link";
import { installOffer } from "./install";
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

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS + STATS_CSS + LEAGUE_CSS + START_CSS + GAME_CSS + AROUND_CSS + tabsCss();
  // The More pages put their styles here when they load, ahead of the site's menu styles.
  const morePages = document.createElement("style");
  morePages.dataset.morePages = "";
  const nav = document.createElement("style");
  nav.textContent = SITE_NAV_CSS;
  document.head.append(style, morePages, nav);
  // Back from signing in: the tab that was open when the sign-in card came up.
  takeReturn(window);
  const links = pageLinks(window, navigator.serviceWorker);
  const push = pushBrowser(window);
  // An iPhone's home-screen app starts with cookies but no storage: take up the league.
  takeCarry(document, browserStore(), (navigator as { standalone?: boolean }).standalone);
  mountPage(
    <LeagueApp
      serverUrl={location.origin}
      storage={tabLeague(window, browserStore(), wasReloaded)}
      fetch={fetchEarly}
      now={() => Date.now()}
      links={links}
      startHash={location.hash}
      push={push}
      install={installOffer(window)}
      tabHistory={browserTabHistory(window)}
    />,
    host,
  );
}
