/** The scouting page: glue between the browser and `ScoutingApp`. */
import { render } from "preact";

import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { STATS_CSS } from "../stats/styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { ScoutingApp } from "./ScoutingApp";
import { SCOUTING_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + LEAGUE_CSS + SCOUTING_CSS + SITE_NAV_CSS;
  document.head.append(style);
  render(
    <ScoutingApp
      serverUrl={location.origin}
      storage={localStorage}
      fetch={(url, init) => fetch(url, init)}
    />,
    host,
  );
}
