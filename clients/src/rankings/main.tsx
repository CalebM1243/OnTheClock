/** The rankings page: glue between the browser and `RankingsApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { STATS_CSS } from "../stats/styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { TAP_CSS } from "../player/Tap";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";
import { RankingsApp } from "./RankingsApp";
import { RANKINGS_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + SITE_NAV_CSS + RANKINGS_CSS + TAP_CSS;
  document.head.append(style);
  mountPage(
    <RankingsApp
      serverUrl={location.origin}
      storage={browserStore()}
      search={location.search}
      fetch={fetchEarly}
    />,
    host,
  );
}
