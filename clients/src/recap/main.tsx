/** The shared recap page: glue between the browser and `RecapApp`. */
import { DASHBOARD_CSS } from "../dashboard/styles";
import { STATS_CSS } from "../stats/styles";
import { mountPage } from "../site/Guard";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { RecapApp } from "./RecapApp";
import { RECAP_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + SITE_NAV_CSS + RECAP_CSS;
  document.head.append(style);
  mountPage(
    <RecapApp
      serverUrl={location.origin}
      fetch={(url, init) => fetch(url, init)}
      id={new URLSearchParams(location.search).get("id") ?? ""}
    />,
    host,
  );
}
