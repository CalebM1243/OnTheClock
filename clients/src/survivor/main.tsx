/** The survivor pool page: glue between the browser and `SurvivorApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { NEXT_STEP_CSS } from "../site/NextStep";
import { CLUB_LOGO_CSS } from "../teams/logo.styles";
import { CLUB_LINK_CSS } from "../site/ClubLink";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { SURVIVOR_CSS } from "./styles";
import { SurvivorApp } from "./SurvivorApp";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS +
    LEAGUE_CSS +
    SITE_NAV_CSS +
    NEXT_STEP_CSS +
    CLUB_LOGO_CSS +
    CLUB_LINK_CSS +
    SURVIVOR_CSS;
  document.head.append(style);
  mountPage(
    <SurvivorApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
