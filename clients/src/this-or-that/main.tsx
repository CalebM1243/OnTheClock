/** This or that: glue between the browser and `ThisOrThatApp`. */
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { TAP_CSS } from "../player/Tap";
import { browserStore } from "../site/browser-store";
import { NARROW_CSS } from "../site/narrow.styles";
import { mountPage } from "../site/Guard";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { THIS_OR_THAT_CSS } from "./styles";
import { ThisOrThatApp } from "./ThisOrThatApp";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS + LEAGUE_CSS + NARROW_CSS + PLAYER_PIC_CSS + THIS_OR_THAT_CSS + TAP_CSS;
  document.head.append(style);
  mountPage(
    <ThisOrThatApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={(url, init) => fetch(url, init)}
    />,
    host,
  );
}
