/** What stands behind a sign-in card (issue #2532): a picture of the page, drawn by the page
 * itself from made-up answers (scripts/gate-images.mjs), and three things it answers. A
 * page not in `PICTURES`, a picture that fails to load, and a person whose sign-in ended keep
 * the card with its door. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { GatedPage } from "./SignInGate";

export const PICTURES: Readonly<Partial<Record<GatedPage, readonly [string, string, string]>>> = {
  league: [
    "What to change in your lineup",
    "Your chance to win this week",
    "Who is worth a claim or a trade",
  ],
  "season-values": [
    "Who gave more than his usual pick",
    "Who gave less",
    "In your scoring and league size",
  ],
  "near-the-goal": [
    "Who gets the ball near the goal line",
    "His share of his team's chances",
    "For the season or the last weeks",
  ],
  "nfl-playoffs": ["Every round of the bracket", "The scores", "The best players of each game"],
  "playoff-pool": ["Who should score most", "Each club's chances", "Who is already taken"],
  today: ["Who is newly hurt", "Who changed clubs", "Your players first"],
  moves: ["Who changed clubs", "What each did last season", "Who is free in your league"],
  depth: ["Who moved up", "Who moved down", "Only the players on your list"],
  touchdowns: [
    "Who scored more than his chances were worth",
    "Who scored fewer",
    "For the season or the last weeks",
  ],
  start: ["Which player to start", "What each is expected to score", "How your scoring counts"],
  board: ["Players in tiers for your league", "Who goes later than he should", "Your own notes"],
  rookies: ["Where each rookie stands", "Where he usually goes", "His place on the depth chart"],
  scouting: [
    "Who each manager may take first",
    "Habits from past drafts",
    "Practice against your league",
  ],
  survivor: [
    "Each club's chance, week by week",
    "The clubs you have used",
    "A plan for the weeks ahead",
  ],
  offenses: [
    "Which teams throw, and which run",
    "How fast each offense plays",
    "Who the ball goes to",
  ],
  "with-without": [
    "Points with a teammate, and without him",
    "How many games each is from",
    "Every game, side by side",
  ],
  schedule: ["Every club's opponents", "Who has a bye, and when", "The weeks of your playoffs"],
  teams: ["Who is next in line", "Who is hurt", "Who each team plays"],
  scoring: ["Who is worth more in your league", "Who is worth less", "What differs from usual"],
  rewind: [
    "What the advice would have picked",
    "Where you differed",
    "How each team would have done",
  ],
  dynasty: ["What each player is worth", "Who is moving up or down", "Whether a trade is fair"],
  outlook: ["Rain and temperature", "Points each club is expected to score", "Which games matter"],
  sunday: [
    "Which game matters most to you",
    "Your starters and your opponents' in each",
    "Every league of yours at once",
  ],
  injuries: ["Who practiced on which day", "Who is listed for the game", "Your own players first"],
  rankings: ["This week and the rest of the season", "By position", "Who moved up or down"],
  timeout: [
    "How soon players come back",
    "How often they miss again",
    "Who is hurt in the same way",
  ],
  stats: ["How the advice did in past drafts", "How sure that is", "How it was measured"],
  strategies: ["Which plans hurt", "Which may help", "What the advice does"],
  leaders: ["The week's best team", "The leaders at each position", "How yours compared"],
  corrections: ["Which scores changed", "By how much", "Whether your matchup turned"],
  career: ["Your record in every league", "Titles and playoffs", "Season by season"],
  picks: ["Who wins each game", "How sure you are", "Your record so far"],
  trending: ["Who everybody is adding", "Who is being dropped", "Who is free in your leagues"],
  standings: ["All eight divisions", "Each club's record", "Who plays next"],
  record: ["Which swaps were advised", "What both players scored", "Whether you made it"],
  seasons: ["The best seasons since 1999", "By position and year", "In your scoring"],
  season: ["How you finished", "Your best player and best week", "Cards to send to your league"],
  rounds: [
    "How often each round paid off",
    "Where each position falls off",
    "Your own picks marked",
  ],
  ages: ["How old the best have been", "Your own players by age", "Who was there again"],
  roles: ["Who is playing more", "Who is playing less", "Who is free in your league"],
};

/** Pages whose picture shows measured results, not made-up players. */
const MEASURED: ReadonlySet<GatedPage> = new Set(["stats", "strategies", "standings"]);

const WIDTH = 390;
const HEIGHT = 320;

function Shot(props: {
  readonly page: GatedPage;
  readonly look: "light" | "dark";
  readonly onError: () => void;
}): JSX.Element {
  return (
    <img
      class={`ots-gate-${props.look}`}
      width={WIDTH}
      height={HEIGHT}
      alt="The page, as it looks signed in"
      loading="lazy"
      decoding="async"
      onError={props.onError}
      src={`../gate/${props.page}-${props.look}.webp`}
    />
  );
}

export default function GatePictureBody(props: { readonly page: GatedPage }): JSX.Element | null {
  const [failed, setFailed] = useState(false);
  const answers = PICTURES[props.page];
  if (answers === undefined) return null;
  return (
    <>
      <style>{CSS}</style>
      <ul class="ots-gate-list">
        {answers.map((one) => (
          <li key={one}>{one}</li>
        ))}
      </ul>
      {!failed && (
        <figure class="ots-gate-shot">
          <figcaption>
            {MEASURED.has(props.page) ? "An example page" : "An example, with made-up players"}
          </figcaption>
          <Shot page={props.page} look="light" onError={() => setFailed(true)} />
          <Shot page={props.page} look="dark" onError={() => setFailed(true)} />
        </figure>
      )}
    </>
  );
}

/* The list reads under the sentence and the picture follows the form: the form comes first on
   a phone, and stands on the left on a laptop. */
const CSS = `
.ots-gate-list { order: 1; margin: 0; padding-left: var(--ot-space-4); text-align: left; max-width: 40ch; font-size: var(--ot-text-sm); color: var(--ot-text-2); }
.ots-gate .otd-setup { order: 2; }
.ots-gate-shot { order: 3; width: 100%; max-width: ${WIDTH}px; margin: 0; }
.ots-gate-shot img { display: block; width: 100%; height: auto; border-radius: var(--ot-radius-md); -webkit-mask-image: linear-gradient(#000 75%, transparent); mask-image: linear-gradient(#000 75%, transparent); }
.ots-gate-shot figcaption { font-size: var(--ot-text-xs); color: var(--ot-muted); }
.ots-gate:has(.ots-gate-shot) .ots-gate-art { display: none; }
.ots-gate .ots-gate-shot .ots-gate-light { display: none; }
@media (prefers-color-scheme: light) {
  :root:not([data-theme="dark"]) .ots-gate .ots-gate-shot .ots-gate-light { display: block; }
  :root:not([data-theme="dark"]) .ots-gate .ots-gate-shot .ots-gate-dark { display: none; }
}
:root[data-theme="light"] .ots-gate .ots-gate-shot .ots-gate-light { display: block; }
:root[data-theme="light"] .ots-gate .ots-gate-shot .ots-gate-dark { display: none; }
@media (min-width: 880px) {
  .ots-frame > .ots-card.ots-gate:has(.ots-gate-shot) { display: grid; grid-template-columns: 1fr 1fr; column-gap: var(--ot-space-6); justify-items: center; align-content: center; max-width: 880px; }
  .ots-gate:has(.ots-gate-shot) > * { grid-column: 1; }
  .ots-gate:has(.ots-gate-shot) > .ots-gate-shot { grid-column: 2; grid-row: 1 / span 8; align-self: center; margin: 0; }
}
`;
