/** The draft rewind page: glue between the browser and `RewindApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { TAP_CSS } from "../player/Tap";
import { STATS_CSS } from "../stats/styles";
import { RewindApp } from "./RewindApp";
import { REWIND_CSS } from "./styles";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + LEAGUE_CSS + REWIND_CSS + TAP_CSS;
  document.head.append(style);
  mountPage(
    <RewindApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
