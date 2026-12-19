/** The prep board page: glue between the browser and `BoardApp`. */
import { render } from "preact";

import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { STATS_CSS } from "../stats/styles";
import { BoardApp } from "./BoardApp";
import { BOARD_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + LEAGUE_CSS + BOARD_CSS + SITE_NAV_CSS;
  document.head.append(style);
  render(
    <BoardApp
      serverUrl={location.origin}
      storage={localStorage}
      fetch={(url, init) => fetch(url, init)}
    />,
    host,
  );
}
