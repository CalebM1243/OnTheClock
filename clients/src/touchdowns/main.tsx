/** Touchdown luck: glue between the browser and `TouchdownsApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { TOUCHDOWNS_CSS } from "./styles";
import { TouchdownsApp } from "./TouchdownsApp";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + LEAGUE_CSS + PLAYER_PIC_CSS + TOUCHDOWNS_CSS;
  document.head.append(style);
  mountPage(
    <TouchdownsApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
