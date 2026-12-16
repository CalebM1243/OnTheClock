/** The waiver page: glue between the browser and `LeagueApp`. */
import { render } from "preact";

import { DASHBOARD_CSS } from "../dashboard/styles";
import { STATS_CSS } from "../stats/styles";
import { LeagueApp } from "./LeagueApp";
import { POWER_CSS } from "./PowerRankings";
import { LEAGUE_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + LEAGUE_CSS + POWER_CSS;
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
