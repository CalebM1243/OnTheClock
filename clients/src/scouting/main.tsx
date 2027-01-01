/** The scouting page: glue between the browser and `ScoutingApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { STATS_CSS } from "../stats/styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { ScoutingApp } from "./ScoutingApp";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { MATES_CSS } from "../mates/styles";
import { SCOUTING_CSS } from "./styles";
import { TEAM_DISC_CSS } from "../site/TeamDisc";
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
    PLAYER_PIC_CSS +
    SCOUTING_CSS +
    MATES_CSS +
    TEAM_DISC_CSS +
    SITE_NAV_CSS +
    TAP_CSS;
  document.head.append(style);
  mountPage(
    <ScoutingApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
