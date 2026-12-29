/** Depth chart watch: glue between the browser and `DepthWatchApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import PAGE from "../dashboard/depth-watch/page.json";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { askedDepth, sentOn } from "../site/opens";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { DepthWatchApp } from "./DepthWatchApp";

const host = document.getElementById("app");
if (host !== null && !sentOn(PAGE)) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + LEAGUE_CSS + PLAYER_PIC_CSS;
  document.head.append(style);
  const { club, days } = askedDepth(location.search);
  mountPage(
    <DepthWatchApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={fetchEarly}
      club={club}
      days={days}
    />,
    host,
  );
}
