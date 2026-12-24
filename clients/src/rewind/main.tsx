/** The draft rewind page: glue between the browser and `RewindApp`. */
import { render } from "preact";

import { DASHBOARD_CSS } from "../dashboard/styles";
import { LEAGUE_CSS } from "../league/styles";
import { STATS_CSS } from "../stats/styles";
import { PicturesFrom } from "../ui/pics";
import { RewindApp } from "./RewindApp";
import { REWIND_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + LEAGUE_CSS + REWIND_CSS;
  document.head.append(style);
  render(
    <PicturesFrom platform="sleeper">
      <RewindApp
        serverUrl={location.origin}
        storage={localStorage}
        fetch={(url, init) => fetch(url, init)}
      />
    </PicturesFrom>,
    host,
  );
}
