/**
 * Connecting a Yahoo account (docs/YAHOO_SEASON.md): the person signs in on Yahoo's own
 * page, which sends them back here with how it went (`?yahoo=connected`). Drawn only
 * where Yahoo leagues are switched on for this account.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { YahooAccountOut } from "../core/api.gen";
import {
  dayText,
  disconnectYahoo,
  loadYahoo,
  startYahoo,
  type AccountFetch,
  type LoadedYahoo,
} from "./load";
import { forgetYahoo } from "./forget-yahoo";
import { savePlatform } from "../league/choice";
import { countAgain } from "../league/league-count";

/** What the address says of a trip to Yahoo that ended without a connection. One that
 * worked needs no words here: the card itself says "Connected since". */
const WENT: Record<string, { readonly good: boolean; readonly text: string }> = {
  cancelled: { good: false, text: "You didn't say yes at Yahoo, so nothing was connected." },
  expired: { good: false, text: "That took too long. Press Connect Yahoo again." },
  failed: { good: false, text: "Yahoo couldn't be connected. Try again in a minute." },
};

/** The parts of `window` the card uses: the address, and the way to Yahoo's page. */
export interface YahooWindow {
  readonly search: string;
  readonly hash: string;
  /** Leave for another page. */
  readonly go: (url: string) => void;
  /** Take `?yahoo=` out of the address, so a reload doesn't say it again. */
  readonly clean: () => void;
}

export function yahooWindow(): YahooWindow {
  return {
    search: location.search,
    hash: location.hash,
    go: (url) => location.assign(url),
    clean: () => history.replaceState(history.state, "", location.pathname + location.hash),
  };
}

/** How the trip to Yahoo went, when the address says. */
const wordIn = (page: YahooWindow): string | null => new URLSearchParams(page.search).get("yahoo");

interface Said {
  readonly good: boolean;
  readonly text: string;
}

export interface YahooCardProps {
  readonly serverUrl: string;
  readonly fetch: AccountFetch;
  readonly token: string;
  readonly page?: YahooWindow;
}

/** What a refused or lost call says. */
function troubleOf(got: Exclude<LoadedYahoo, { kind: "ok" }>): Said {
  return {
    good: false,
    text:
      got.kind === "problem"
        ? got.message
        : "You're no longer signed in. Reload the page and sign in again.",
  };
}

/** The way to Yahoo's page and, when Yahoo ended the permission itself, the way to delete
 * the marks still kept, without connecting again. */
function NotConnected(props: {
  readonly marks: number;
  readonly busy: boolean;
  readonly onConnect: () => void;
  readonly onDelete: () => void;
}): JSX.Element {
  const { marks, busy } = props;
  const them = marks === 1 ? "mark" : "marks";
  return (
    <>
      {marks > 0 && (
        <p>
          Yahoo is no longer connected, but we still keep {marks} {them} you made on its trade
          ideas.
        </p>
      )}
      <div class="ota-yahoo-go">
        <button
          type="button"
          class="ot-btn"
          data-kind="primary"
          disabled={busy}
          onClick={props.onConnect}
        >
          {busy ? "One moment…" : "Connect Yahoo"}
        </button>
        {marks > 0 && (
          <button type="button" class="ot-btn" disabled={busy} onClick={props.onDelete}>
            Delete my {them}
          </button>
        )}
      </div>
    </>
  );
}

/** Yahoo was connected: how many leagues the person has is counted again. What is known stays
 * until then, so someone with several still finds them on the League page. */
function recount(): void {
  try {
    countAgain(globalThis.localStorage);
  } catch {
    // Blocked storage: nothing was counted.
  }
}

/** The League page opens on Yahoo's leagues, not on another site's league. */
function showYahoo(): void {
  try {
    savePlatform(globalThis.localStorage, "yahoo");
  } catch {
    // Blocked storage: the League page asks which site.
  }
}

const DISCONNECTED: Said = {
  good: true,
  text: "Yahoo is disconnected, and we deleted what we had read from it and what you marked on its trade ideas. You can also remove Handcuff in your Yahoo account's own settings.",
};

/** Back from Yahoo's page, the browser may show this one just as it was left: waiting. */
function useWoken(woken: () => void): void {
  useEffect(() => {
    const back = (event: PageTransitionEvent): void => {
      if (event.persisted) woken();
    };
    window.addEventListener("pageshow", back);
    return () => window.removeEventListener("pageshow", back);
  }, []);
}

export function YahooCard(props: YahooCardProps): JSX.Element | null {
  const { serverUrl, fetch, token } = props;
  const [page] = useState(() => props.page ?? yahooWindow());
  const [yahoo, setYahoo] = useState<YahooAccountOut | null>(null);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<Said | null>(() => WENT[wordIn(page) ?? ""] ?? null);
  const card = useRef<HTMLElement>(null);
  useEffect(() => {
    let live = true;
    void loadYahoo(fetch, serverUrl, token).then((got) => {
      // A read that fails shows no card: Yahoo is an extra on this page.
      if (live && got.kind === "ok") setYahoo(got.yahoo);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token]);
  useWoken(() => setBusy(false));
  const shown = yahoo?.available === true;
  useEffect(() => {
    if (!shown) return;
    // Sent here to connect, or back from Yahoo: the card arrives after the page did.
    const back = wordIn(page) !== null;
    if (wordIn(page) === "connected") recount();
    if (page.hash === "#yahoo" || back) card.current?.scrollIntoView?.();
    if (back) page.clean();
  }, [shown]);
  if (yahoo === null || !shown) return null;

  const connect = (): void => {
    setBusy(true);
    setSaid(null);
    void startYahoo(fetch, serverUrl, token).then((got) => {
      if (got.kind === "go") return void page.go(got.url); // stays busy: the page is leaving
      setBusy(false);
      setSaid(troubleOf(got));
    });
  };
  const disconnect = (): void => {
    setBusy(true);
    setSaid(null);
    void disconnectYahoo(fetch, serverUrl, token).then((got) => {
      setBusy(false);
      if (got.kind !== "ok") return void setSaid(troubleOf(got));
      forgetYahoo();
      setYahoo({ ...got.yahoo, available: true });
      setSaid(DISCONNECTED);
    });
  };
  return (
    <section id="yahoo" class="ots-card" aria-labelledby="ota-yahoo" ref={card}>
      <h2 id="ota-yahoo">Yahoo leagues</h2>
      <p>
        {yahoo.connected
          ? `Connected${yahoo.connectedAt === null ? "" : ` since ${dayText(yahoo.connectedAt)}`}. We can read your fantasy leagues and never change them.`
          : "Connect Yahoo to see your Yahoo leagues here. You sign in on Yahoo's own page, and we can only read your leagues, never change them."}
      </p>
      {yahoo.connected ? (
        <div class="ota-yahoo-go">
          <a class="ot-btn" data-kind="primary" href="/app/league/" onClick={showYahoo}>
            Choose your league
          </a>
          <button type="button" class="ot-btn" disabled={busy} onClick={disconnect}>
            {busy ? "Disconnecting…" : "Disconnect Yahoo"}
          </button>
        </div>
      ) : (
        <NotConnected
          marks={yahoo.savedMarks}
          busy={busy}
          onConnect={connect}
          onDelete={disconnect}
        />
      )}
      {said !== null && (
        <p class={said.good ? "ots-meaning" : "otd-problem"} role={said.good ? "status" : "alert"}>
          {said.text}
        </p>
      )}
    </section>
  );
}
