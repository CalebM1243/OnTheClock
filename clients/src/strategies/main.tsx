/** The strategies page: glue between the browser and `StrategiesApp`. */

import { DASHBOARD_CSS } from "../dashboard/styles";
import { STATS_CSS } from "../stats/styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { StrategiesApp } from "./StrategiesApp";
import { STRATEGIES_CSS } from "./styles";
import { mountPage } from "../site/Guard";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  // The dashboard's styles for the key form, the stats page's for the cards and
  // charts, then this page's own.
  style.textContent = DASHBOARD_CSS + STATS_CSS + STRATEGIES_CSS + SITE_NAV_CSS;
  document.head.append(style);
  mountPage(
    host,
    <StrategiesApp
      serverUrl={location.origin}
      storage={localStorage}
      fetch={(url, init) => fetch(url, init)}
    />,
  );
}
