/** The trade chart page: glue between the browser and `TradeChartApp`. */
import { TAP_CSS } from "../player/Tap";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { TRADE_CHART_CSS } from "./styles";
import { TradeChartApp } from "./TradeChartApp";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + LEAGUE_CSS + PLAYER_PIC_CSS + TRADE_CHART_CSS + TAP_CSS;
  document.head.append(style);
  mountPage(
    <TradeChartApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={(url, init) => fetch(url, init)}
    />,
    host,
  );
}
