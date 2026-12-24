/**
 * "Keep Handcuff on your phone" (issue #1192): one card under This week's list, on a phone
 * or tablet that hasn't added the site yet. It is shown only once this week's answer has
 * arrived, so nobody is asked before seeing what the page does, and an iPhone copies a
 * finished sign-in. Never a pop-up. "Not now" hides it for good on this phone.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import { IphoneSteps } from "../site/IphoneSteps";
import type { InstallOffer } from "./install";
import { keepCarry } from "./iphone-carry";
import type { Platform } from "./load";

/** Not cleared by signing out: it is about this phone, not the person's league. */
export const NOT_NOW_KEY = "ontheclock.add-to-phone.v1";
export const MENU_STEPS = "Open the browser's menu and choose Add to Home screen.";

export interface KeepOnPhoneProps {
  readonly install: InstallOffer;
  readonly storage: TextStore;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string | null;
  readonly withKey: boolean;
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
  const [asked, setAsked] = useState(false);
  useEffect(() => install.watch(() => setChanges((n) => n + 1)), [install]);
  if (hidden || !install.phone || install.standalone || install.added()) return null;
  const notNow = (): void => {
    setHidden(true);
    try {
      storage.setItem(NOT_NOW_KEY, "1");
    } catch {
      // Nowhere to keep it: hidden while the page is open.
    }
  };
  const ask = (): void => {
    setAsked(true);
    // Yes and no both end the card: the browser's question can't be asked twice.
    void install.ask().then((yes) => (yes ? setHidden(true) : notNow()));
  };
  return (
    <section class="ots-card otl-keep" aria-labelledby="otl-keep-title">
      <h2 id="otl-keep-title">Keep Handcuff on your phone</h2>
      <p>
        Opens full screen from its own icon.
        {install.ios && " On iPhone it is also what makes kickoff alerts possible."}
      </p>
      {install.ios ? (
        <IphoneWay {...props} />
      ) : (
        !install.canAsk() && !asked && <p class="otl-note">{MENU_STEPS}</p>
      )}
      <p class="otl-keep-actions">
        {!install.ios && install.canAsk() && (
          <button type="button" class="ot-btn" onClick={ask}>
            Add to home screen
          </button>
        )}
        <button type="button" class="otl-refresh" onClick={notNow}>
          Not now
        </button>
        <a href="/app/guide/#add-to-phone">More about this</a>
      </p>
    </section>
  );
}
