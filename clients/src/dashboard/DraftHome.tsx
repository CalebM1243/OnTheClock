/** The Draft page's own look around its form: the drawn draft board beside it, the link box
 * with its button, and the cards that lead to the rest of the site. */
import { isBetweenSeasons } from "../league/kickoff";
import type { ComponentChildren, JSX } from "preact";

import type { Problem } from "../league/pasted";
import { DraftBox } from "./league-draft";

/** Under the page's title: short enough for one line on a phone (the page's first screen,
 * site/first-screen.tsx, says the same). */
export const DRAFT_LINE = "Who to take, and who will still be there.";
export const AUCTION_LINE = "What to bid, and when to let go.";

/** The line for the league saved at the last visit (theme-init.js looks for the same
 * thing before the first paint). */
export function draftLine(storage: { getItem(key: string): string | null }): string {
  try {
    const saved = JSON.parse(storage.getItem("ontheclock.setup.v1") ?? "null") as {
      auction?: unknown;
    } | null;
    return saved?.auction === true ? AUCTION_LINE : DRAFT_LINE;
  } catch {
    return DRAFT_LINE;
  }
}

/** Four rounds of a made-up draft as position tags; the amber one is your turn. */
const ROUNDS: readonly (readonly string[])[] = [
  ["RB", "RB", "WR", "WR", "RB", "WR"],
  ["WR", "TE", "RB", "QB", "WR", "RB"],
  ["RB", "WR", "you", "", "", ""],
  ["", "", "", "", "", ""],
];

export function BoardArt(props: {
  /** No spot is known: no tile says "You". */
  readonly noSpot?: boolean;
}): JSX.Element {
  return (
    <div class="otd-art" aria-hidden="true">
      {ROUNDS.flatMap((round, r) =>
        round.map((tile, i) => {
          const spot = tile === "you" && props.noSpot === true ? "" : tile;
          return (
            <span key={`${r}.${i}`} class="ot-hue" data-pos={spot}>
              {spot === "you" ? "You" : spot}
            </span>
          );
        }),
      )}
    </div>
  );
}

/** What went wrong with the box, and a page to go to for it when there is one. */
function ProblemLine(props: { readonly problem: Problem }): JSX.Element {
  const { message, link } = props.problem;
  return (
    <div class="otd-problem" role="alert">
      {message}
      {link === undefined ? null : (
        <>
          {" "}
          <a href={link.href}>{link.label}</a>
        </>
      )}
    </div>
  );
}

/** The link box, what went wrong with it, and its button (beside the box on a computer). */
export function LinkBox(props: {
  readonly value: string;
  readonly onInput: (value: string) => void;
  readonly problem: Problem | null;
  readonly reading: boolean;
}): JSX.Element {
  return (
    <div class="otd-box">
      <DraftBox value={props.value} onInput={props.onInput} />
      {props.problem === null ? null : <ProblemLine problem={props.problem} />}
      <button type="submit" disabled={props.reading}>
        Follow the draft
      </button>
    </div>
  );
}

function Tile(props: {
  readonly href: string;
  readonly title: string;
  readonly line: string;
  readonly children: ComponentChildren;
}): JSX.Element {
  return (
    <a href={props.href}>
      <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true">
        {props.children}
      </svg>
      <span>
        {props.title}
        <small>{props.line}</small>
      </span>
    </a>
  );
}

/** Where to go from here, under the form: the rest of the site is in the menu and footer.
 * What the card above already offers is left out: practice before a draft, and after it,
 * with the season on, nothing is left (the card goes to the week itself). Once a league's season is over the
 * next draft is what there is, as for someone with no league. */
/** The League tile's words. With no draft ahead or done with, there is no "this week". */
function leagueTile(stage: "before" | "over" | undefined): readonly [string, string] {
  if (stage === "before") return ["Your league", "Your draft, and getting ready"];
  if (stage === "over") return ["Your league", "Last season, and what's next"];
  return isBetweenSeasons(Date.now())
    ? ["Your league", "Lineups, waivers and trades in season"]
    : ["Your league this week", "Lineup, waivers and trades"];
}

export function PageLinks(props: {
  readonly stage?: "before" | "after" | "over" | undefined;
}): JSX.Element | null {
  const { stage } = props;
  if (stage === "after") return null;
  const [title, line] = leagueTile(stage);
  return (
    <nav class="otd-tiles" aria-label="More to do">
      <Tile href="/app/league/" title={title} line={line}>
        <path d="M7 4h10v5a5 5 0 0 1-10 0zM7 6H4v1a3 3 0 0 0 3 3M17 6h3v1a3 3 0 0 1-3 3M12 14v4M8 20h8" />
      </Tile>
      <Tile href="/app/board/" title="Get ready for a draft" line="Every player in tiers">
        <path d="M4 6h16M4 12h11M4 18h6" />
      </Tile>
      {stage === undefined || stage === "over" ? (
        <Tile
          href="/app/practice/"
          title="Practice draft"
          line="Against drafters who pick like people"
        >
          <path d="M12 21a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM12 9v4l3 2M10 2h4" />
        </Tile>
      ) : null}
    </nav>
  );
}
