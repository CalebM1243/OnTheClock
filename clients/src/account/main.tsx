/** The account page: glue between the browser and `AccountApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { STATS_CSS } from "../stats/styles";
import { AccountApp } from "./AccountApp";
import { ACCOUNT_CSS } from "./styles";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + ACCOUNT_CSS;
  document.head.append(style);
  mountPage(
    <AccountApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={fetchEarly}
      alertsFetch={(url, init) => fetch(url, init)}
    />,
    host,
  );
}
