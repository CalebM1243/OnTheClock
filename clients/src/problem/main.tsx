/** The report page: glue between the browser and `ProblemApp`. */
import { render } from "preact";

import { DASHBOARD_CSS } from "../dashboard/styles";
import { STATS_CSS } from "../stats/styles";
import { ProblemApp } from "./ProblemApp";
import { PROBLEM_CSS } from "./styles";
import { browserStore } from "../site/browser-store";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + PROBLEM_CSS;
  document.head.append(style);
  render(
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
