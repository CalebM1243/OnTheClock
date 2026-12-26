/** The try-a-draft page: glue between the browser and `TryApp`. */
import { render } from "preact";

import { keyHeaders } from "../core/ask";
import { loadRemembered } from "../dashboard/remembered";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { probeAccount } from "../site/account-probe";
import { guarded } from "../site/Guard";
import { PicturesFrom } from "../ui/pics";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { TryApp } from "./TryApp";
import { TRY_CSS } from "./styles";
import { browserStore } from "../site/browser-store";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + PLAYER_PIC_CSS + TRY_CSS;
  document.head.append(style);
  // Only read, for the owner trying the page before it opens: nothing is ever stored.
  const { token } = loadRemembered(browserStore());
  render(
    guarded(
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
    ),
    host,
  );
}
