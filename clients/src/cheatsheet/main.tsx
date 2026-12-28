/** The cheat sheet page: glue between the browser and `CheatSheetApp`. */
import { fetchPlacedTags } from "../core/list-order";
import { TAP_CSS } from "../player/Tap";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { STATS_CSS } from "../stats/styles";
import { NEXT_STEP_CSS } from "../site/NextStep";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { CheatSheetApp } from "./CheatSheetApp";
import { CHEATSHEET_CSS } from "./styles";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS + STATS_CSS + CHEATSHEET_CSS + NEXT_STEP_CSS + SITE_NAV_CSS + TAP_CSS;
  document.head.append(style);
  mountPage(
    <CheatSheetApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={(url, init) => fetch(url, init)}
      loadTags={(token) =>
        fetchPlacedTags(
          (url, init) => fetch(url, { ...init, credentials: "same-origin", cache: "no-store" }),
          location.origin,
          token,
        )
      }
    />,
    host,
  );
}
