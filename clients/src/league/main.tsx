/** The waiver page: glue between the browser and `LeagueApp`. */
import { render } from "preact";

import { DASHBOARD_CSS } from "../dashboard/styles";
import { STATS_CSS } from "../stats/styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { LeagueApp } from "./LeagueApp";
import { pageLinks } from "./deep-link";
import { tabLeague, wasReloaded } from "./page-league";
import { pushBrowser } from "./phone-alerts";
import { browserTabHistory } from "./tab-history";
import { START_CSS } from "./start.styles";
import { LEAGUE_CSS } from "./styles";
import { tabsCss } from "./tabs";
import { browserStore } from "../site/browser-store";
import { takeReturn } from "../site/return-tab";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + LEAGUE_CSS + START_CSS + tabsCss();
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
  render(
    <LeagueApp
      serverUrl={location.origin}
      storage={tabLeague(window, browserStore(), wasReloaded)}
      fetch={(url, init) => fetch(url, init)}
      now={() => Date.now()}
      links={links}
      startHash={location.hash}
      push={push}
      tabHistory={browserTabHistory(window)}
    />,
    host,
  );
}
