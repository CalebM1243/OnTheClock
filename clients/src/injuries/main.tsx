/** The injury report page: glue between the browser and `InjuriesApp`. */
import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { InjuriesApp } from "./InjuriesApp";
import { INJURIES_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + LEAGUE_CSS + INJURIES_CSS;
  document.head.append(style);
  mountPage(
    <InjuriesApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={(url, init) => fetch(url, init)}
    />,
    host,
  );
}
