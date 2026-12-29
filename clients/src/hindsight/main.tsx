/** The best possible draft page: glue between the browser and `HindsightApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { REWIND_CSS } from "../rewind/styles";
import { STATS_CSS } from "../stats/styles";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";
import { HindsightApp } from "./HindsightApp";
import { HINDSIGHT_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + LEAGUE_CSS + REWIND_CSS + HINDSIGHT_CSS;
  document.head.append(style);
  mountPage(
    <HindsightApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={fetchEarly}
      search={location.search}
    />,
    host,
  );
}
