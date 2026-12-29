/** The "how long is he out" page: glue between the browser and `TimeOutApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { STATS_CSS } from "../stats/styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";
import { TimeOutApp } from "./TimeOutApp";
import { TIMEOUT_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + SITE_NAV_CSS + TIMEOUT_CSS;
  document.head.append(style);
  mountPage(
    <TimeOutApp
      serverUrl={location.origin}
      search={location.search}
      storage={browserStore()}
      fetch={fetchEarly}
    />,
    host,
  );
}
