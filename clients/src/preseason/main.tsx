/** The preseason page: glue between the browser and `PreseasonApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { TAP_CSS } from "../player/Tap";
import { browserStore } from "../site/browser-store";
import { CLUB_LINK_CSS } from "../site/ClubLink";
import { mountPage } from "../site/Guard";
import { CLUB_LOGO_CSS } from "../teams/logo.styles";
import { PreseasonApp } from "./PreseasonApp";
import { PRESEASON_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS + LEAGUE_CSS + CLUB_LOGO_CSS + PRESEASON_CSS + CLUB_LINK_CSS + TAP_CSS;
  document.head.append(style);
  mountPage(
    <PreseasonApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
