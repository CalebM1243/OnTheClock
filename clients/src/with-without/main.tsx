/** The page on playing with and without a teammate: glue between the browser and
 * `WithWithoutApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { STATS_CSS } from "../stats/styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { TAP_CSS } from "../player/Tap";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";
import { SPLIT_CSS, WITH_WITHOUT_CSS } from "./styles";
import { WithWithoutApp } from "./WithWithoutApp";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS + STATS_CSS + LEAGUE_CSS + SPLIT_CSS + WITH_WITHOUT_CSS + TAP_CSS + SITE_NAV_CSS;
  document.head.append(style);
  mountPage(
    <WithWithoutApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={fetchEarly}
      search={location.search}
      onAddress={(search) => history.replaceState(history.state, "", location.pathname + search)}
    />,
    host,
  );
}
