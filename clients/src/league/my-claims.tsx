/**
 * The button in the moves card that opens "My claims" (issue #3123), and the sheet while it
 * is open. The sheet is a script of its own, fetched at the first tap.
 */
import { createContext, type JSX } from "preact";
import { useContext, useState } from "preact/hooks";

import type { WaiverAdvice } from "../core/api.gen";
import type { KeepersFetch } from "../keepers/ask";
import { part } from "../site/later";
import { DropsLeague } from "./DropChoices";
import { OnlyPages } from "./limit";
import type { Asking } from "./find-player";
import { ageText } from "./load";
import type { Whose } from "./marked-done";

/** Whose list it is, where the page knows: set with the done marks. */
export const ClaimsWhose = createContext<Whose | null>(null);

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
