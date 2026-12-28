/** "Who should I start?": glue between the browser and `StartApp`. */
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { StartApp } from "./StartApp";
import { START_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + LEAGUE_CSS + PLAYER_PIC_CSS + START_CSS;
  document.head.append(style);
  mountPage(
    <StartApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={(url, init) => fetch(url, init)}
      search={location.search}
      onAddress={(query) => history.replaceState(history.state, "", `${location.pathname}${query}`)}
    />,
    host,
  );
}
