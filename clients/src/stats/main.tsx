/** The stats page: glue between the browser and `StatsApp`. */

import { DASHBOARD_CSS } from "../dashboard/styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { StatsApp } from "./StatsApp";
import { STATS_CSS } from "./styles";
import { mountPage } from "../site/Guard";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  // The dashboard's styles first for its setup form, then the page's own over them.
  style.textContent = DASHBOARD_CSS + STATS_CSS + SITE_NAV_CSS;
  document.head.append(style);
  mountPage(
    host,
    <StatsApp
      serverUrl={location.origin}
      storage={localStorage}
      fetch={(url, init) => fetch(url, init)}
    />,
  );
}
