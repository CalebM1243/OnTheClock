/** The practice page: glue between the browser and `PracticeApp`. */
import { TAP_CSS } from "../player/Tap";
import { saveTag } from "../core/save-tag";
import { fetchPlacedTags } from "../core/list-order";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { PicturesFrom } from "../ui/pics";
import { FROM_TRY_CSS } from "./from-try.styles";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { AGAIN_CSS } from "./again.styles";
import { loadPanel } from "./PanelLater";
import { PracticeApp } from "./PracticeApp";
import { PRACTICE_CSS } from "./styles";
import { mountPage } from "../site/Guard";
import { followLink } from "../site/league-link";
import { browserStore } from "../site/browser-store";

const host = document.getElementById("app");
if (host !== null) {
  const styles = (css: string): HTMLStyleElement => {
    const style = document.createElement("style");
    style.textContent = css;
    return style;
  };
  // The panel's own styles come with its code, in this place (PanelLater.tsx).
  const panel = styles("");
  panel.dataset.panel = "";
  document.head.append(
    styles(DASHBOARD_CSS),
    panel,
    styles(PLAYER_PIC_CSS + PRACTICE_CSS + AGAIN_CSS + FROM_TRY_CSS + TAP_CSS),
  );
  const asked = new URLSearchParams(location.search);
  followLink(browserStore(), asked.get("league"), asked.get("espn"));
  mountPage(
    <PicturesFrom platform="sleeper">
      <PracticeApp
        serverUrl={location.origin}
        storage={browserStore()}
        fetch={(url, init) => fetch(url, init)}
        leagueFromAddress={asked.get("league")}
        espnFromAddress={asked.get("espn")}
        loadTags={(token) =>
          fetchPlacedTags(
            (url, init) => fetch(url, { ...init, credentials: "same-origin", cache: "no-store" }),
            location.origin,
            token,
          )
        }
        saveTag={(token, tag) =>
          saveTag(
            (url, init) => fetch(url, { ...init, credentials: "same-origin", cache: "no-store" }),
            location.origin,
            token,
            tag,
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
