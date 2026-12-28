/** The draft class page: glue between the browser and `DraftClassApp`. */
import { loadRemembered } from "../dashboard/remembered";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { TAP_CSS } from "../player/Tap";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { STATS_CSS } from "../stats/styles";
import { DraftClassApp } from "./DraftClassApp";
import { CLASS_CSS } from "./styles";
import { CLUB_LINK_CSS } from "../site/ClubLink";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS + STATS_CSS + PLAYER_PIC_CSS + CLASS_CSS + TAP_CSS + CLUB_LINK_CSS;
  document.head.append(style);
  mountPage(
    <DraftClassApp
      serverUrl={location.origin}
      fetch={(url, init) => fetch(url, init)}
      token={loadRemembered(browserStore()).token}
    />,
    host,
  );
}
