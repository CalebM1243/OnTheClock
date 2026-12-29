/** The game weather page: glue between the browser and `OutlookApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { OutlookApp } from "./OutlookApp";
import { OUTLOOK_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + LEAGUE_CSS + OUTLOOK_CSS;
  document.head.append(style);
  mountPage(
    <OutlookApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
