/** The rookies page: glue between the browser and `RookiesApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { TAP_CSS } from "../player/Tap";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { STAR_CSS } from "../ui/star.styles";
import { RookiesApp } from "./RookiesApp";
import { ROOKIES_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS + LEAGUE_CSS + STAR_CSS + PLAYER_PIC_CSS + SITE_NAV_CSS + TAP_CSS + ROOKIES_CSS;
  document.head.append(style);
  mountPage(
    <RookiesApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
