/** The strategies page: glue between the browser and `StrategiesApp`. */
import { fetchEarly } from "../core/early";
import type { Strategies } from "../core/api.gen";
import { drawnData, start } from "../site/drawn";
import { StrategiesApp } from "./StrategiesApp";

const host = document.getElementById("app");
if (host !== null) {
  start(
    host,
    <StrategiesApp
      drawn={drawnData() as Strategies | null}
      serverUrl={location.origin}
      storage={localStorage}
      fetch={fetchEarly}
    />,
  );
}
