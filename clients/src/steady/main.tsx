/** The Steady page: glue between the browser and `SteadyApp`. */
import { DASHBOARD_CSS } from "../dashboard/styles";
import { STATS_CSS } from "../stats/styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { SteadyApp } from "./SteadyApp";
import { STEADY_CSS } from "./styles";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + SITE_NAV_CSS + STEADY_CSS;
  document.head.append(style);
  mountPage(
    <SteadyApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={(url, init) => fetch(url, init)}
    />,
    host,
  );
}
