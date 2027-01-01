/** The "What each round gives" page: glue between the browser and `RoundsApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { RoundsApp } from "./RoundsApp";
import { ROUNDS_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + SITE_NAV_CSS + ROUNDS_CSS + PLAYER_PIC_CSS;
  document.head.append(style);
  mountPage(
    <RoundsApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
