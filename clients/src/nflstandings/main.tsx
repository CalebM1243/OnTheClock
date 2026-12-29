/** The NFL standings page: glue between the browser and `StandingsApp`. */
import { fetchEarly } from "../core/early";
import { CLUB_LINK_CSS } from "../site/ClubLink";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { NEXT_STEP_CSS } from "../site/NextStep";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { StandingsApp } from "./StandingsApp";
import { STANDINGS_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS + LEAGUE_CSS + SITE_NAV_CSS + NEXT_STEP_CSS + STANDINGS_CSS + CLUB_LINK_CSS;
  document.head.append(style);
  mountPage(
    <StandingsApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
