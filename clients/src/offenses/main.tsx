/** The page on how offenses play: glue between the browser and `OffensesApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { STATS_CSS } from "../stats/styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";
import { OffensesApp } from "./OffensesApp";
import { OFFENSES_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + LEAGUE_CSS + OFFENSES_CSS + SITE_NAV_CSS;
  document.head.append(style);
  mountPage(
    <OffensesApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
