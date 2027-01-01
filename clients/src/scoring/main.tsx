/** The scoring page: glue between the browser and `ScoringApp`. */
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { STATS_CSS } from "../stats/styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { ScoringApp } from "./ScoringApp";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { SCORING_CSS } from "./styles";
import { TAP_CSS } from "../player/Tap";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS + STATS_CSS + LEAGUE_CSS + PLAYER_PIC_CSS + SCORING_CSS + SITE_NAV_CSS + TAP_CSS;
  document.head.append(style);
  mountPage(
    <ScoringApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={(url, init) => fetch(url, init)}
    />,
    host,
  );
}
