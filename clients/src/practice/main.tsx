/** The practice page: glue between the browser and `PracticeApp`. */
import { TAP_CSS } from "../player/Tap";
import { fetchTags } from "../core/tags";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { PicturesFrom } from "../ui/pics";
import { PAGE_PANEL_CSS } from "../dashboard/sideways.styles";
import { loadPanel } from "./PanelLater";
import { FROM_TRY_CSS } from "./from-try.styles";
import { PracticeApp } from "./PracticeApp";
import { PRACTICE_CSS } from "./styles";
import { render } from "../site/mount";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + PAGE_PANEL_CSS + PRACTICE_CSS + TAP_CSS + FROM_TRY_CSS;
  document.head.append(style);
  render(
    <PicturesFrom platform="sleeper">
      <PracticeApp
        serverUrl={location.origin}
        storage={localStorage}
        fetch={(url, init) => fetch(url, init)}
        leagueFromAddress={new URLSearchParams(location.search).get("league")}
        espnFromAddress={new URLSearchParams(location.search).get("espn")}
        loadTags={(token) =>
          fetchTags(
            (url, init) => fetch(url, { ...init, credentials: "same-origin", cache: "no-store" }),
            location.origin,
            token,
          )
        }
        search={location.search}
        onCarried={() => history.replaceState(null, "", location.pathname)}
      />
    </PicturesFrom>,
    host,
  );
  // The form is up: get the panel a draft needs. One that got lost is asked for at the start.
  loadPanel().catch(() => undefined);
}
