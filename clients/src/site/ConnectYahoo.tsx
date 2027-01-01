/** "Connect Yahoo" wherever a page needs it: one press leads to Yahoo's own page. The code
 * for that comes with the press; if it can't start, the account page takes over and says why. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { YAHOO_CONNECT_PAGE } from "./problem-words";

export function ConnectYahoo(): JSX.Element {
  const [busy, setBusy] = useState(false);
  const press = (event: MouseEvent): void => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return; // a new tab
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    void import("./yahoo-start")
      .then((start) => start.yahooAddress())
      .catch(() => YAHOO_CONNECT_PAGE)
      .then((address) => {
        setBusy(false); // coming back with the browser's Back button finds it ready
        location.assign(address);
      });
  };
  return (
    <a class="ot-btn" data-kind="primary" href={YAHOO_CONNECT_PAGE} onClick={press}>
      {busy ? "One moment…" : "Connect Yahoo"}
    </a>
  );
}
