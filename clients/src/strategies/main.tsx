/** The strategies page: glue between the browser and `StrategiesApp`. */
import { render } from "preact";

import { DASHBOARD_CSS } from "../dashboard/styles";
import { STATS_CSS } from "../stats/styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { StrategiesApp } from "./StrategiesApp";
import { STRATEGIES_CSS } from "./styles";
import { browserStore } from "../site/browser-store";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  // The dashboard's styles for the key form, the stats page's for the cards and
  // charts, then this page's own.
  style.textContent = DASHBOARD_CSS + STATS_CSS + STRATEGIES_CSS + SITE_NAV_CSS;
  document.head.append(style);
  render(
    <StrategiesApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={(url, init) => fetch(url, init)}
    />,
    host,
  );
}
