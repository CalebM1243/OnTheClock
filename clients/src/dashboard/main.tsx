/** The dashboard page: glue between the browser and `App`. */
import { render } from "preact";

import { PANEL_CSS } from "../ui/styles";
import { App } from "./app";
import { DASHBOARD_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + PANEL_CSS;
  document.head.append(style);
  render(
    <App
      serverUrl={location.origin}
      storage={localStorage}
      draftFromAddress={new URLSearchParams(location.search).get("draft")}
    />,
    host,
  );
}
