/** The best of the week page: glue between the browser and `LeadersApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { TAP_CSS } from "../player/Tap";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { NEXT_STEP_CSS } from "../site/NextStep";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { LeadersApp, type Hash } from "./LeadersApp";
import { LEADERS_CSS } from "./styles";

const hash: Hash = {
  read: () => location.hash,
  watch: (changed) => {
    const moved = (): void => {
      changed();
      scrollTo(0, 0);
    };
    addEventListener("hashchange", moved);
    return () => removeEventListener("hashchange", moved);
  },
};

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS +
    LEAGUE_CSS +
    PLAYER_PIC_CSS +
    SITE_NAV_CSS +
    NEXT_STEP_CSS +
    LEADERS_CSS +
    TAP_CSS;
  document.head.append(style);
  mountPage(
    <LeadersApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={fetchEarly}
      hash={hash}
    />,
    host,
  );
}
