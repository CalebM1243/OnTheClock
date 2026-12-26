/** The try-a-draft page: glue between the browser and `TryApp`. */
import { render } from "preact";

import { keyHeaders } from "../core/ask";
import { loadRemembered } from "../dashboard/remembered";
import { probeAccount } from "../site/account-probe";
import { PicturesFrom } from "../ui/pics";
import { TryApp } from "./TryApp";

const host = document.getElementById("app");
if (host !== null) {
  // Only read, for the owner trying the page before it opens: nothing is ever stored.
  const { token } = loadRemembered(localStorage);
  render(
    <PicturesFrom platform="sleeper">
      <TryApp
        fetch={(url, init) =>
          fetch(url, {
            ...init,
            credentials: "same-origin",
            headers: keyHeaders(location.origin, token),
          })
        }
        probe={() => probeAccount()}
        reducedMotion={matchMedia("(prefers-reduced-motion: reduce)").matches}
      />
    </PicturesFrom>,
    host,
  );
}
