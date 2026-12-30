/** The trade check page: glue between the browser and `TradeCheckApp`. */
import { DASHBOARD_CSS } from "../dashboard/styles";
import { KEEPERS_CSS } from "../keepers/styles";
import { LEAGUE_CSS } from "../league/styles";
import PAGE from "../dashboard/trade-check/page.json";
import { mountPage } from "../site/Guard";
import { sentOn } from "../site/opens";
import { browserStore } from "../site/browser-store";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { TRADE_CHECK_CSS } from "./styles";
import { TradeCheckApp } from "./TradeCheckApp";

const host = document.getElementById("app");
if (host !== null && !sentOn(PAGE)) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + LEAGUE_CSS + PLAYER_PIC_CSS + KEEPERS_CSS + TRADE_CHECK_CSS;
  document.head.append(style);
  mountPage(
    <TradeCheckApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={(url, init) => fetch(url, init)}
    />,
    host,
  );
}
