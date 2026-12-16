/** The waiver page: glue between the browser and `LeagueApp`. */
import { render } from "preact";

import { DASHBOARD_CSS } from "../dashboard/styles";
import { STATS_CSS } from "../stats/styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { LeagueApp } from "./LeagueApp";
import { LEAGUE_CSS } from "./styles";
import { tabsCss } from "./tabs";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + LEAGUE_CSS + tabsCss() + SITE_NAV_CSS;
  document.head.append(style);
  render(
    <LeagueApp
      serverUrl={location.origin}
      storage={localStorage}
      fetch={(url, init) => fetch(url, init)}
      now={() => Date.now()}
    />,
    host,
  );
}
