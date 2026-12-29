/** The best seasons page: glue between the browser and `SeasonsApp`. */
import { DASHBOARD_CSS } from "../dashboard/styles";
import { STATS_CSS } from "../stats/styles";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { SeasonsApp } from "./SeasonsApp";
import { SEASONS_CSS } from "./styles";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + SITE_NAV_CSS + SEASONS_CSS + PLAYER_PIC_CSS;
  document.head.append(style);
  mountPage(
    <SeasonsApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={(url, init) => fetch(url, init)}
      player={
        /^\d{2}-\d{7}$/.exec(new URLSearchParams(location.search).get("player") ?? "")?.[0] ?? null
      }
    />,
    host,
  );
}
