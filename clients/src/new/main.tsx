/** The What's new page: glue between the browser and `NewApp`. */
import { DASHBOARD_CSS } from "../dashboard/styles";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { STATS_CSS } from "../stats/styles";
import { NewApp } from "./NewApp";
import { NEW_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + NEW_CSS;
  document.head.append(style);
  mountPage(<NewApp storage={browserStore()} />, host);
}
