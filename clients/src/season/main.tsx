/** The season cards page: glue between the browser and `SeasonApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { STATS_CSS } from "../stats/styles";
import { SeasonApp } from "./SeasonApp";
import { SEASON_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + SEASON_CSS;
  document.head.append(style);
  mountPage(
    <SeasonApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
