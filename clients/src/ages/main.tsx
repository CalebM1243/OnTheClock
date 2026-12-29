/** The "How old the best are" page: glue between the browser and `AgesApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { TAP_CSS } from "../player/Tap";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { AgesApp } from "./AgesApp";
import { AGES_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + SITE_NAV_CSS + AGES_CSS + PLAYER_PIC_CSS + TAP_CSS;
  document.head.append(style);
  mountPage(
    <AgesApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
