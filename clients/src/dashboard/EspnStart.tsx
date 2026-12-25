/** The Draft page's lead card for a chosen ESPN league that has no draft card (#1455): its
 * draft needs no link, so the card says where it starts. */
import type { JSX } from "preact";

import { chosenEspnLeague } from "../league/espn-choice";
import { SendLink } from "../league/EspnSteps";
import { onPhone } from "../league/to-computer";
import { keptEspnLeague } from "../site/espn-names";
import type { TextStore } from "./remembered";

export function EspnStart(props: {
  readonly storage: TextStore;
  /** Tests say which; the browser's own answer by default. */
  readonly phone?: boolean;
}): JSX.Element {
  const name = keptEspnLeague(props.storage, chosenEspnLeague(props.storage))?.name;
  return (
    <section class="ots-card otl-topcard otd-espnstart" aria-labelledby="otd-espnstart-title">
      {name === undefined ? null : <p class="otd-espnstart-league">{name}</p>}
      <h2 id="otd-espnstart-title">Open your draft room on ESPN</h2>
      <p class="otd-espnstart-say">On the computer with the extension. Your board shows up here.</p>
      {(props.phone ?? onPhone()) ? <SendLink /> : null}
    </section>
  );
}
