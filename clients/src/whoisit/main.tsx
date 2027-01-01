/** Who is it?: glue between the browser and `WhoIsItApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { STATS_CSS } from "../stats/styles";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { WhoIsItApp } from "./WhoIsItApp";
import { WHOISIT_CSS } from "./styles";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + SITE_NAV_CSS + WHOISIT_CSS + PLAYER_PIC_CSS;
  document.head.append(style);
  mountPage(
    <WhoIsItApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
