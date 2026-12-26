/** The strategies page: glue between the browser and `StrategiesApp`. */
import type { Strategies } from "../core/api.gen";
import { drawnData, start } from "../site/drawn";
import { guarded } from "../site/Guard";
import { StrategiesApp } from "./StrategiesApp";

const host = document.getElementById("app");
if (host !== null) {
  start(
    host,
    guarded(
      <StrategiesApp
        drawn={drawnData() as Strategies | null}
        serverUrl={location.origin}
        storage={localStorage}
        fetch={(url, init) => fetch(url, init)}
      />,
    ),
  );
}
