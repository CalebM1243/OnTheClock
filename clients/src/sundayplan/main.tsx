/** The "Your Sunday" page: glue between the browser and `SundayPlanApp`. */
import { DASHBOARD_CSS } from "../dashboard/styles";
import { TAP_CSS } from "../player/Tap";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";
import { CLUB_LINK_CSS } from "../site/ClubLink";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { SundayPlanApp } from "./SundayPlanApp";
import { SUNDAY_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + PLAYER_PIC_CSS + TAP_CSS + SUNDAY_CSS + CLUB_LINK_CSS;
  document.head.append(style);
  mountPage(
    <SundayPlanApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={(url, init) => fetch(url, init)}
      now={() => Date.now()}
    />,
    host,
  );
}
