/** The milestones page: glue between the browser and `MilestonesApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { STATS_CSS } from "../stats/styles";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { TAP_CSS } from "../player/Tap";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";
import { MilestonesApp } from "./MilestonesApp";
import { MILESTONES_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS + STATS_CSS + MILESTONES_CSS + PLAYER_PIC_CSS + SITE_NAV_CSS + TAP_CSS;
  document.head.append(style);
  mountPage(
    <MilestonesApp serverUrl={location.origin} fetch={fetchEarly} storage={browserStore()} />,
    host,
  );
}
