/** The "Can't make your draft" page: glue between the browser and `AwayApp`. */
import { fetchPlacedTags } from "../core/list-order";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { AwayApp } from "./AwayApp";
import { AWAY_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + SITE_NAV_CSS + PLAYER_PIC_CSS + AWAY_CSS;
  document.head.append(style);
  mountPage(
    <AwayApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={(url, init) => fetch(url, init)}
      loadTags={(token) =>
        fetchPlacedTags(
          (url, init) => fetch(url, { ...init, credentials: "same-origin", cache: "no-store" }),
          location.origin,
          token,
        )
      }
    />,
    host,
  );
}
