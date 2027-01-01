/** The trending page: glue between the browser and `TrendingApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { TAP_CSS } from "../player/Tap";
import { browserStore } from "../site/browser-store";
import { NARROW_CSS } from "../site/narrow.styles";
import { mountPage } from "../site/Guard";
import { TRENDING_CSS } from "./styles";
import { TrendingApp } from "./TrendingApp";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + LEAGUE_CSS + NARROW_CSS + TRENDING_CSS + TAP_CSS;
  document.head.append(style);
  mountPage(
    <TrendingApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
