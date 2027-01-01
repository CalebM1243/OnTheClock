/** The Picks page: glue between the browser and `PicksApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";
import { PicksApp } from "./PicksApp";
import { PICKS_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + LEAGUE_CSS + PICKS_CSS;
  document.head.append(style);
  mountPage(
    <PicksApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
