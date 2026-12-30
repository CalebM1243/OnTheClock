/** The "Monday mock" page: glue between the browser and `MondayApp`. */
import { DASHBOARD_CSS } from "../dashboard/styles";
import { TAP_CSS } from "../player/Tap";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { followLink } from "../site/league-link";
import { DRAFT_BOARD_CSS } from "../ui/draft-board.styles";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { MondayApp } from "./MondayApp";
import { MONDAY_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS + SITE_NAV_CSS + PLAYER_PIC_CSS + TAP_CSS + DRAFT_BOARD_CSS + MONDAY_CSS;
  document.head.append(style);
  const asked = new URLSearchParams(location.search);
  followLink(browserStore(), asked.get("league"), asked.get("espn"));
  mountPage(
    <MondayApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={(url, init) => fetch(url, init)}
    />,
    host,
  );
}
