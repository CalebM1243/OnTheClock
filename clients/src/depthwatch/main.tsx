/** Depth chart watch: glue between the browser and `DepthWatchApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { DepthWatchApp } from "./DepthWatchApp";
import { DAYS, MONTH } from "./load";
import { DEPTH_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + LEAGUE_CSS + PLAYER_PIC_CSS + DEPTH_CSS;
  document.head.append(style);
  const asked = new URLSearchParams(location.search);
  const club = asked.get("club") ?? "";
  mountPage(
    <DepthWatchApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={fetchEarly}
      club={/^[A-Z]{2,3}$/.test(club) ? club : ""}
      days={asked.get("days") === String(MONTH) ? MONTH : DAYS}
    />,
    host,
  );
}
