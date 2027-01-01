/** The grade page: glue between the browser and `GradeApp`. */
import { DASHBOARD_CSS } from "../dashboard/styles";
import { loadRemembered } from "../dashboard/remembered";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";
import { GradeApp } from "./GradeApp";
import { withKey } from "./load";
import { GRADE_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + GRADE_CSS;
  document.head.append(style);
  const get = withKey(loadRemembered(browserStore()).token);
  mountPage(<GradeApp get={get} />, host);
}
