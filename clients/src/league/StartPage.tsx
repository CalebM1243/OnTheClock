/**
 * The League page before a league is chosen: find the league, beside what it gives. The tabs wait until there is a league
 * for them to read.
 */
import type { JSX } from "preact";

import { Icon, type IconName } from "../site/Icon";
import { PageTitle } from "../site/PageTitle";
import { LeagueChooser, type ChooserProps } from "./LeagueChooser";

const GIVES: readonly { readonly icon: IconName; readonly name: string; readonly text: string }[] =
  [
    { icon: "swords", name: "This week", text: "Your matchup and your chance to win it" },
    { icon: "clipboard-list", name: "Lineup", text: "Who to start and who to sit" },
    { icon: "trending-up", name: "Waivers", text: "Who to pick up and who to drop" },
    { icon: "arrow-left-right", name: "Trades", text: "Offers that help your team" },
    {
      icon: "list-ordered",
      name: "And more",
      text: "Playoff odds, rankings, rivalries and awards",
    },
  ];

/** What choosing a league opens. */
function WhatYouGet(): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby="otl-gives-title">
      <h2 id="otl-gives-title">What you get</h2>
      <ul class="otl-gives">
        {GIVES.map((give) => (
          <li key={give.name}>
            <span class="otl-give-icon">
              <Icon name={give.icon} />
            </span>
            <span class="otl-team-words">
              <strong class="otl-team-name">{give.name}</strong>
              <span class="otl-team-sub">{give.text}</span>
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Signed out, the page shows the sign-in gate instead (site/SignInGate.tsx). */
export function StartPage(props: ChooserProps): JSX.Element {
  return (
    <>
      <PageTitle id="otl-pick-title" line="Every page then reads your own team.">
        Choose your league
      </PageTitle>
      <div class="otl-page otl-start" data-cols>
        <div class="otl-col">
          <section class="ots-card otl-topcard" aria-labelledby="otl-find-title">
            <h2 id="otl-find-title">Where is your league?</h2>
            <LeagueChooser {...props} />
          </section>
        </div>
        <WhatYouGet />
      </div>
    </>
  );
}
