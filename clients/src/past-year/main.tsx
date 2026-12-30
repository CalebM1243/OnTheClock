/** Draft a past year: glue between the browser and `PastYearApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { STATS_CSS } from "../stats/styles";
import { DRAFT_BOARD_CSS } from "../ui/draft-board.styles";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { PastYearApp } from "./PastYearApp";
import { PAST_YEAR_CSS } from "./styles";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS + STATS_CSS + SITE_NAV_CSS + PAST_YEAR_CSS + PLAYER_PIC_CSS + DRAFT_BOARD_CSS;
  document.head.append(style);
  mountPage(
    <PastYearApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
