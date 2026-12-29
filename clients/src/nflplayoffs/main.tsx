/** The NFL playoff bracket page: glue between the browser and `BracketApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { BracketApp } from "./BracketApp";
import { BRACKET_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + PLAYER_PIC_CSS + BRACKET_CSS;
  document.head.append(style);
  mountPage(
    <BracketApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
