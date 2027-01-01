/** The dynasty trade page: glue between the browser and `DynastyApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { STATS_CSS } from "../stats/styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { DynastyApp } from "./DynastyApp";
import { DYNASTY_CSS } from "./styles";
import { TAP_CSS } from "../player/Tap";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + SITE_NAV_CSS + DYNASTY_CSS + TAP_CSS;
  document.head.append(style);
  mountPage(
    <DynastyApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={fetchEarly}
      thisYear={nextRookieDraft(new Date())}
    />,
    host,
  );
}

/** The next rookie draft's season: this year's until its draft is over (rookie drafts
 * run May to August), next year's after. */
function nextRookieDraft(today: Date): number {
  return today.getMonth() >= 8 ? today.getFullYear() + 1 : today.getFullYear();
}
