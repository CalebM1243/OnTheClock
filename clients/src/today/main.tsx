/** Player news: glue between the browser and `TodayApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { TAP_CSS } from "../player/Tap";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { NARROW_CSS } from "../site/narrow.styles";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { TODAY_CSS } from "./styles";
import { askedDepth } from "../site/opens";
import { TodayApp } from "./TodayApp";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS + LEAGUE_CSS + PLAYER_PIC_CSS + NARROW_CSS + TODAY_CSS + TAP_CSS;
  document.head.append(style);
  const asked = new URLSearchParams(location.search);
  const view = asked.get("view");
  mountPage(
    <TodayApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={fetchEarly}
      onlyMine={asked.get("only") === "mine"}
      view={view === "moves" || view === "depth" ? view : "all"}
      {...askedDepth(location.search)}
    />,
    host,
  );
}
