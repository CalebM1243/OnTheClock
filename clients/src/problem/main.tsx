/** The report page: glue between the browser and `ProblemApp`. */

import { DASHBOARD_CSS } from "../dashboard/styles";
import { STATS_CSS } from "../stats/styles";
import { ProblemApp } from "./ProblemApp";
import { PROBLEM_CSS } from "./styles";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + PROBLEM_CSS;
  document.head.append(style);
  mountPage(
    <ProblemApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={(url, init) => fetch(url, init)}
      search={location.search}
      userAgent={navigator.userAgent}
    />,
    host,
  );
}
