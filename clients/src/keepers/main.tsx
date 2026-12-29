/** The keeper page: glue between the browser and `KeepersApp`. */
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { STATS_CSS } from "../stats/styles";
import { KeepersApp } from "./KeepersApp";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { KEEPERS_CSS } from "./styles";
import { TAP_CSS } from "../player/Tap";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS + STATS_CSS + LEAGUE_CSS + PLAYER_PIC_CSS + KEEPERS_CSS + TAP_CSS;
  document.head.append(style);
  mountPage(
    <KeepersApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={(url, init) => fetch(url, init)}
      search={location.search}
      hash={location.hash}
    />,
    host,
  );
}
