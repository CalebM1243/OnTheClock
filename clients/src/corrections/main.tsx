/** The score corrections page: glue between the browser and `CorrectionsApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { TAP_CSS } from "../player/Tap";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { CorrectionsApp } from "./CorrectionsApp";
import { CORRECTIONS_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS + LEAGUE_CSS + PLAYER_PIC_CSS + CORRECTIONS_CSS + SITE_NAV_CSS + TAP_CSS;
  document.head.append(style);
  mountPage(
    <CorrectionsApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
