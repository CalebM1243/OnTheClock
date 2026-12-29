/** Sunday on the TV: glue between the browser and `SundayApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { TEAM_DISC_CSS } from "../site/TeamDisc";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { SUNDAY_CSS } from "./styles";
import { SundayApp } from "./SundayApp";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + TEAM_DISC_CSS + SITE_NAV_CSS + SUNDAY_CSS;
  document.head.append(style);
  mountPage(
    <SundayApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
