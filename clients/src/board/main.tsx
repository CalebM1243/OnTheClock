/** The prep board page: glue between the browser and `BoardApp`. */
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { NEXT_STEP_CSS } from "../site/NextStep";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { STATS_CSS } from "../stats/styles";
import { fetchEarly } from "../core/early";
import { BoardApp } from "./BoardApp";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { BOARD_CSS } from "./styles";
import { STAR_CSS } from "../ui/star.styles";
import { TAP_CSS } from "../player/Tap";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS +
    STATS_CSS +
    LEAGUE_CSS +
    STAR_CSS +
    BOARD_CSS +
    PLAYER_PIC_CSS +
    NEXT_STEP_CSS +
    SITE_NAV_CSS +
    TAP_CSS;
  document.head.append(style);
  mountPage(
    <BoardApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
