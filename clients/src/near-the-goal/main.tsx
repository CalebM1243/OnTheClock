/** The page on chances near the goal line: glue between the browser and `NearGoalApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { STATS_CSS } from "../stats/styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { TAP_CSS } from "../player/Tap";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";
import { NearGoalApp } from "./NearGoalApp";
import { NEAR_GOAL_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS +
    STATS_CSS +
    LEAGUE_CSS +
    PLAYER_PIC_CSS +
    NEAR_GOAL_CSS +
    SITE_NAV_CSS +
    TAP_CSS;
  document.head.append(style);
  mountPage(
    <NearGoalApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
