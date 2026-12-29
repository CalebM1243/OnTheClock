/**
 * "Add it to your Home Screen" (issues #1192, #1431): one row under This week's lineup, on a
 * phone or tablet that hasn't added the site yet. A tap opens the steps; where the browser
 * can ask by itself, the row has its button instead. It is shown only once this week's
 * answer has arrived, so nobody is asked before seeing what the page does, and an iPhone
 * copies a finished sign-in. Never a pop-up, and not while Sunday's and Monday's games are
 * on. The x hides it for good on this phone.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import { focusHeading } from "../site/AgainButton";
import { Icon } from "../site/Icon";
import { IphoneSteps } from "../site/IphoneSteps";
import { Logo } from "../ui/common";
import type { InstallOffer } from "./install";
import { keepCarry } from "./iphone-carry";
import type { Platform } from "./load";

/** Not cleared by signing out: it is about this phone, not the person's league. */
export const NOT_NOW_KEY = "ontheclock.add-to-phone.v1";
export const MENU_STEPS = "Open the browser's menu and choose Add to Home screen.";

const TITLE = "Add it to your Home Screen";

const EASTERN = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/New_York",
  weekday: "short",
  hour: "numeric",
  hourCycle: "h23",
});

/** From the Sunday 1 PM Eastern kickoffs until 6 AM on Tuesday the page is about the games. */
export function gamesOn(now: number): boolean {
  const parts = EASTERN.formatToParts(now);
  const day = parts.find((part) => part.type === "weekday")?.value;
  const hour = Number(parts.find((part) => part.type === "hour")?.value);
  return day === "Mon" || (day === "Sun" && hour >= 13) || (day === "Tue" && hour < 6);
}

export interface KeepOnPhoneProps {
  readonly install: InstallOffer;
  readonly storage: TextStore;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string | null;
  readonly withKey: boolean;
  /** The time (epoch ms). */
  readonly now: number;
}

function IphoneWay(props: KeepOnPhoneProps): JSX.Element {
  const { platform, leagueId, username } = props;
  // While the steps show, keep the league for the app they add (iphone-carry.ts).
  useEffect(
    () => keepCarry(document, platform, leagueId, username),
    [platform, leagueId, username],
  );
  return <IphoneSteps withKey={props.withKey} />;
}

export function KeepOnPhone(props: KeepOnPhoneProps): JSX.Element | null {
  const { install, storage } = props;
  const [hidden, setHidden] = useState(() => storage.getItem(NOT_NOW_KEY) !== null);
  const [, setChanges] = useState(0);
  const [open, setOpen] = useState(false);
  useEffect(() => install.watch(() => setChanges((n) => n + 1)), [install]);
  if (hidden || !install.phone || install.standalone || install.added()) return null;
  if (gamesOn(props.now)) return null;
  const hide = (): void => {
    focusHeading(); // the button goes with the card
    setHidden(true);
  };
  const notNow = (): void => {
    hide();
    try {
      storage.setItem(NOT_NOW_KEY, "1");
    } catch {
      // Nowhere to keep it: hidden while the page is open.
    }
  };
  const ask = (): void => {
    // Yes and no both end the card: the browser's question can't be asked twice.
    void install.ask().then((yes) => (yes ? hide() : notNow()));
  };
  const oneTap = !install.ios && install.canAsk();
  const why = install.ios ? "Needed for kickoff alerts" : "Opens full screen from its own icon";
  return (
    <section class="ots-card otl-keep" aria-labelledby="otl-keep-title">
      <div class="otl-keep-row">
        <span class="otl-keep-mark">
          <Logo size={28} />
        </span>
        <div class="otl-keep-words">
          <h2 id="otl-keep-title">
            {oneTap ? (
              TITLE
            ) : (
              <button
                type="button"
                class="otl-keep-open"
                aria-expanded={open}
                onClick={() => setOpen(!open)}
              >
                {TITLE}
              </button>
            )}
          </h2>
          <p class="otl-note">{why}</p>
        </div>
        {oneTap ? (
          <button type="button" class="ot-btn" onClick={ask}>
            Add
          </button>
        ) : (
          <Icon name="chevron-right" />
        )}
        <button
          type="button"
          class="otl-keep-x"
          aria-label="Don't show this again"
          onClick={notNow}
        >
          <Icon name="x" />
        </button>
      </div>
      {open && !oneTap && (
        <div class="otl-keep-steps">
          {install.ios ? <IphoneWay {...props} /> : <p>{MENU_STEPS}</p>}
          <a href="/app/guide/#add-to-phone">More about this</a>
        </div>
      )}
    </section>
  );
}
