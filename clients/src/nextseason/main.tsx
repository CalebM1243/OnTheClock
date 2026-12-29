/** The early picks page: glue between the browser and `NextSeasonApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { STATS_CSS } from "../stats/styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { TAP_CSS } from "../player/Tap";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";
import { NextSeasonApp } from "./NextSeasonApp";
import { NEXT_SEASON_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS + STATS_CSS + LEAGUE_CSS + SITE_NAV_CSS + NEXT_SEASON_CSS + TAP_CSS;
  document.head.append(style);
  mountPage(
    <NextSeasonApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
