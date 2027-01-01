/** The steals and busts page: glue between the browser and `SeasonValuesApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { TAP_CSS } from "../player/Tap";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { STATS_CSS } from "../stats/styles";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { SeasonValuesApp } from "./SeasonValuesApp";
import { SEASON_VALUES_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS +
    STATS_CSS +
    LEAGUE_CSS +
    SEASON_VALUES_CSS +
    PLAYER_PIC_CSS +
    SITE_NAV_CSS +
    TAP_CSS;
  document.head.append(style);
  mountPage(
    <SeasonValuesApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
