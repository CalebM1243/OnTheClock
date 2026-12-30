/**
 * The button in the moves card that opens "My claims" (issue #3123), and the sheet while it
 * is open. The sheet is a script of its own, fetched at the first tap.
 */
import { createContext, type JSX } from "preact";
import { useContext, useState } from "preact/hooks";

import type { FreePlayerOut, WaiverAdvice } from "../core/api.gen";
import type { KeepersFetch } from "../keepers/ask";
import { part } from "../site/later";
import { keepClaims, keptClaims } from "./claims-keep";
import { addLine, MOST_LINES } from "./claims-model";
import { lineFor, suggestedLines } from "./claims-start";
import { DropsLeague } from "./DropChoices";
import { OnlyPages } from "./limit";
import type { Asking } from "./find-player";
import { ageText } from "./load";
import type { Whose } from "./marked-done";

/** Whose list it is, where the page knows: set with the done marks. */
export const ClaimsWhose = createContext<Whose | null>(null);

/** The advice the list is made beside, for the free players' own button. */
export const ClaimsFrom = createContext<WaiverAdvice | null>(null);

const sheet = part(
  "claims",
  () => import("./ClaimsSheet"),
  () => "",
  <span />,
  "claims",
);

/** Brings the sheet's script: tests wait for it. */
export const loadClaimsSheet = sheet.load;

/** Claims make no sense for a team that is out, best ball, or with pickups off. */
export function claimable(advice: WaiverAdvice): boolean {
  if (advice.addsOff === true || advice.bestBall === true) return false;
  return (advice.guillotine ?? null) === null;
}

/** "Rosters and money from ESPN, 2 days ago." for a league read on ESPN. */
function readLine(advice: WaiverAdvice, now: number): string | undefined {
  const age = ageText(advice.projectionsAt, now);
  return age === "" ? undefined : `Rosters and money from ESPN, ${age.replace(" old", " ago")}.`;
}

function Open(props: {
  readonly advice: WaiverAdvice;
  readonly now: number;
  readonly whose: Whose;
  readonly league: Asking;
  readonly onClose: () => void;
}): JSX.Element {
  const got = sheet.useIt("your claims");
  if (got.here === null) return got.wait;
  const { advice, whose, league, onClose } = props;
  const { fetch, serverUrl, token, leagueId, username } = league;
  const platform = league.platform === "espn" ? "espn" : "sleeper";
  return (
    <got.here.ClaimsSheet
      whose={whose}
      advice={advice}
      owners={{
        fetch,
        serverUrl,
        token,
        platform,
        leagueId,
        ...(username === null ? {} : { user: username }),
      }}
      finder={{ fetch: fetch as KeepersFetch, serverUrl, token, onKeyProblem: () => {} }}
      spots={null}
      minBid={0}
      readLine={platform === "espn" ? readLine(advice, props.now) : undefined}
      onClose={onClose}
    />
  );
}

export function MyClaims(props: {
  readonly advice: WaiverAdvice;
  readonly now: number;
}): JSX.Element | null {
  const whose = useContext(ClaimsWhose);
  const league = useContext(DropsLeague);
  const [open, setOpen] = useState(false);
  // The sample league asks the server nothing, and the sheet would.
  const sample = useContext(OnlyPages) !== null;
  if (sample) return null;
  if (whose === null || whose.who === null || league === null) return null;
  if (league.platform === "yahoo" || !claimable(props.advice)) return null;
  return (
    <p class="otl-myclaims">
      <button type="button" class="ot-btn" onClick={() => setOpen(true)}>
        My claims
      </button>
      {open && <Open {...props} whose={whose} league={league} onClose={() => setOpen(false)} />}
    </p>
  );
}

/** "Add to my claims" on a free player who has to be claimed: he goes to the foot of the
 * list, with the drop his row names. A list not yet touched starts from the suggestions, as
 * the sheet does. */
export function AddClaim({ row }: { readonly row: FreePlayerOut }): JSX.Element | null {
  const whose = useContext(ClaimsWhose);
  const advice = useContext(ClaimsFrom);
  const sample = useContext(OnlyPages) !== null;
  const [, added] = useState(0);
  if (sample || whose === null || whose.who === null) return null;
  if (advice === null || !claimable(advice)) return null;
  if (row.addable === "now" || row.addable === "no") return null;
  const kept = keptClaims(whose, advice.week);
  const lines = kept?.lines ?? suggestedLines(advice);
  const { playerId } = row.player;
  if (lines.some((line) => line.id === playerId)) return <p role="status">In My claims.</p>;
  if (lines.length >= MOST_LINES) return <p>Your claim list is full.</p>;
  const add = (): void => {
    const bid = advice.budgetLeft === null ? null : 0;
    const next = addLine(lines, lineFor(row.player, bid, row.drop));
    keepClaims(whose, advice.week, { lines: next, typed: kept?.typed ?? [] });
    added((n) => n + 1);
  };
  return (
    <p>
      <button type="button" class="ot-btn" data-kind="quiet" onClick={add}>
        Add to my claims
        <span class="ot-sr">: {row.player.name}</span>
      </button>
    </p>
  );
}
