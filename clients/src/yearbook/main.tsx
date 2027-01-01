/** The yearbook page: glue between the browser and `YearbookApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { BRACKET_CSS } from "../league/bracket.styles";
import { RESULT_BOARD_CSS } from "../league/result-board.styles";
import { LEAGUE_CSS } from "../league/styles";
import { TAP_CSS } from "../player/Tap";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { YEARBOOK_CSS } from "./styles";
import { YearbookApp } from "./YearbookApp";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = [
    DASHBOARD_CSS,
    LEAGUE_CSS,
    BRACKET_CSS,
    RESULT_BOARD_CSS,
    PLAYER_PIC_CSS,
    SITE_NAV_CSS,
    TAP_CSS,
    YEARBOOK_CSS,
  ].join("");
  document.head.append(style);
  mountPage(
    <YearbookApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
