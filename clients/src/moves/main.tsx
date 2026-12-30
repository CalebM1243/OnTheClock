/** Who went where: glue between the browser and `MovesApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import PAGE from "../dashboard/moves/page.json";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { sentOn } from "../site/opens";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { MovesApp } from "./MovesApp";

const host = document.getElementById("app");
if (host !== null && !sentOn(PAGE)) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + LEAGUE_CSS + PLAYER_PIC_CSS;
  document.head.append(style);
  mountPage(
    <MovesApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
