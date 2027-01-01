/** Defenses and kickers ahead: glue between the browser and `StreamersApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { STREAMERS_CSS } from "./styles";
import { StreamersApp } from "./StreamersApp";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + LEAGUE_CSS + SITE_NAV_CSS + STREAMERS_CSS;
  document.head.append(style);
  mountPage(
    <StreamersApp
      serverUrl={location.origin}
      search={location.search}
      storage={browserStore()}
      fetch={fetchEarly}
    />,
    host,
  );
}
