/** The Everything page: glue between the browser and `EverythingApp`. */
import { DASHBOARD_CSS } from "../dashboard/styles";
import { browserStore } from "../site/browser-store";
import { mountPage } from "../site/Guard";
import { STATS_CSS } from "../stats/styles";
import { EverythingApp } from "./EverythingApp";
import { ALL_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + ALL_CSS;
  document.head.append(style);
  mountPage(<EverythingApp storage={browserStore()} />, host);
}
