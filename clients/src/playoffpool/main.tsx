/** The playoff pool page: glue between the browser and `PoolApp`. */
import { fetchEarly } from "../core/early";
import { CLUB_LINK_CSS } from "../site/ClubLink";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";
import { CLUB_LOGO_CSS } from "../teams/logo.styles";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { PoolApp } from "./PoolApp";
import { POOL_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + PLAYER_PIC_CSS + CLUB_LOGO_CSS + CLUB_LINK_CSS + POOL_CSS;
  document.head.append(style);
  mountPage(
    <PoolApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
