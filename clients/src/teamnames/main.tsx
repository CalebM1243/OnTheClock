/** The team names page: the script takes over the drawn page. */
import { browserStore } from "../site/browser-store";
import { start } from "../site/drawn";
import { guarded } from "../site/Guard";
import { TeamNamesPage } from "./TeamNamesPage";

const host = document.getElementById("app");
if (host !== null) {
  start(
    host,
    guarded(
      <TeamNamesPage
        serverUrl={location.origin}
        storage={browserStore()}
        fetch={(url, init) => fetch(url, init)}
        copy={(text) => navigator.clipboard.writeText(text)}
      />,
    ),
  );
}
