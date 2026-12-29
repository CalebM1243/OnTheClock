/**
 * The League page before a league is chosen: a new person's first page after signing in.
 * It asks one thing at a time: where the league is, then the one thing that site needs
 * (a Sleeper username; for ESPN the extension, once, on a computer). A person with one
 * league never has to pick it: it opens. The tabs wait until there is a league to read.
 */
import type { JSX } from "preact";
import { useEffect, useRef } from "preact/hooks";

import { Icon, type IconName } from "../site/Icon";
import { PageTitle } from "../site/PageTitle";
import { useAccountProbe } from "../site/account-probe";
import { isBetweenSeasons } from "./kickoff";
import { LeagueChooser, type ChooserProps } from "./LeagueChooser";
import { hasPlatform, TYPED_USER_KEY } from "./load";
import { loadListedEspn } from "./espn-listed";
import { NoLeagueYet } from "./StartFoot";

const GIVES: readonly { readonly icon: IconName; readonly name: string; readonly text: string }[] =
  [
    {
      icon: "clipboard-list",
      name: "Before your draft",
      text: "Practice in your own league, and players ranked for its scoring",
    },
    {
      icon: "timer",
      name: "On draft night",
      text: "Who to take, and who will probably still be there next time",
    },
    {
      icon: "trending-up",
      name: "Every week after",
      text: "Who to start, who to pick up, and offers worth making",
    },
  ];

/** Between seasons, what works today stands first. */
const RIGHT_NOW = {
  icon: "list-ordered",
  name: "Right now",
  text: "How your season went, and a practice draft any time",
} as const;

/** What choosing a league opens. */
function WhatYouGet(props: { readonly now: number }): JSX.Element {
  const gives = isBetweenSeasons(props.now) ? [RIGHT_NOW, ...GIVES] : GIVES;
  return (
    <section class="otl-gives" aria-labelledby="otl-gives-title">
      <h2 id="otl-gives-title">What you get</h2>
      <ul>
        {gives.map((give) => (
          <li key={give.name}>
            <span class="otl-give-icon">
              <Icon name={give.icon} />
            </span>
            <span class="otl-give-words">
              <strong>{give.name}</strong>
              <span>{give.text}</span>
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** A person who set the extension up before signing in here, or signs in on a second device,
 * already has an ESPN league at the server: it is used without asking where the league is.
 * Asked once, only while nothing was chosen or typed in this browser. */
function useEspnAlreadyRead(props: ChooserProps, ready: boolean): void {
  const { fetch, serverUrl, token, storage } = props;
  const latest = useRef(props);
  latest.current = props;
  useEffect(() => {
    const untouched = (): boolean =>
      !hasPlatform(storage) &&
      (storage.getItem(TYPED_USER_KEY) ?? "") === "" &&
      // The front page has just shown their Sleeper league: that one opens.
      props.userShown !== true;
    if (!ready || !untouched()) return undefined;
    let live = true;
    void loadListedEspn(fetch, serverUrl, token, { quick: true }).then((result) => {
      if (!live || result.kind !== "ok" || result.leagues.length === 0) return;
      if (untouched()) latest.current.onPlatform("espn");
    });
    return () => {
      live = false;
    };
  }, [ready, fetch, serverUrl, token, storage]);
}

/** Signed out, the page shows the sign-in gate instead (site/SignInGate.tsx). */
export function StartPage(props: ChooserProps): JSX.Element {
  const probe = useAccountProbe();
  useEspnAlreadyRead(props, probe?.signedIn === true || props.token !== "");
  return (
    <>
      <PageTitle line="Pick your league to see your team.">Find your team</PageTitle>
      <div class="otl-start">
        <section class="ots-card otl-topcard otl-start-card" aria-labelledby="otl-pick-title">
          <h2 id="otl-pick-title" data-page-heading tabIndex={-1}>
            Where is your league?
          </h2>
          <LeagueChooser {...props} start />
          {/* ESPN's own line comes with its chooser, which knows what it is showing. */}
          {props.platform === "espn" ? null : <NoLeagueYet />}
        </section>
        <WhatYouGet now={(props.now ?? Date.now)()} />
      </div>
      <p class="otl-note otl-whostart">
        <a href="/app/start/">No league? Compare any two to four players</a>
      </p>
    </>
  );
}
