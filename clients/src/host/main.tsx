/** Host a draft: glue between the browser and `HostApp`. `?tv` is the TV's window. */
import { DASHBOARD_CSS } from "../dashboard/styles";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { TV_ROUND_CSS } from "../site/tv-round";
import { TV_SOUND_CSS } from "../site/tv-sound";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { HostApp } from "./HostApp";
import { HOST_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS + SITE_NAV_CSS + PLAYER_PIC_CSS + HOST_CSS + TV_ROUND_CSS + TV_SOUND_CSS;
  document.head.append(style);
  mountPage(
    <HostApp
      storage={browserStore()}
      fetch={(url, init) => fetch(url, init)}
      door={{ serverUrl: location.origin, fetch: (url, init) => fetch(url, init) }}
      tv={new URLSearchParams(location.search).has("tv")}
    />,
    host,
  );
}
