/** The handcuffs page: glue between the browser and `HandcuffsApp`. */
import { drawnData, start } from "../site/drawn";
import { browserStore } from "../site/browser-store";
import { guarded } from "../site/Guard";
import { HandcuffsApp } from "./HandcuffsApp";

const host = document.getElementById("app");
if (host !== null) {
  start(
    host,
    guarded(
      <HandcuffsApp
        drawn={drawnData()}
        serverUrl={location.origin}
        fetch={(url, init) => fetch(url, init)}
        storage={browserStore()}
      />,
    ),
  );
}
