/**
 * What an ESPN league shows once its last visit is too old: the NFL week has turned since,
 * or it was over a week ago. ESPN shows a private league only to its own managers, so the
 * person's own computer brings it here. On a computer the one button opens the league
 * there; on a phone it sends that link to the computer. Either way the page looks again by
 * itself when the person comes back to it.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { shareLink } from "../getext/load";
import { Empty } from "../site/Empty";
import { onPhone, sharing, useLookOnReturn } from "./to-computer";
import { ESPN_EXPIRED, ESPN_REOPEN, EXPIRED_VISIT } from "./load";
import { platformLink } from "./platform-link";

export type EspnOld = "week" | "expired";

/** Which kind of old an answer's words mean; `null` for anything else. */
export function espnOldOf(message: string): EspnOld | null {
  if (message === ESPN_REOPEN) return "week";
  return message === ESPN_EXPIRED || message === EXPIRED_VISIT ? "expired" : null;
}

const HEADING: Readonly<Record<EspnOld, string>> = {
  week: "A new week has started",
  expired: "It's been over a week",
};
const SAYS: Readonly<Record<EspnOld, string>> = {
  week: "What we have of your league is from last week.",
  expired: "What we have of your league is too old to use.",
};

/** From January until summer a season that is over looks the same from here. */
function maybeOver(now: Date): string {
  return now.getMonth() < 7 ? " If your season is over, there is nothing left to do." : "";
}

/** When the person last asked for a fresh look, for this browser tab. The look takes the
 * page away and brings it back, so it is kept outside the component. */
const LOOKED_KEY = "otc-espn-looked:";
const LOOK_COUNTS_MS = 10 * 60_000;

/** Whether a look a moment ago is why this still says the same. */
function lookedInVain(league: string): boolean {
  try {
    const at = Number(sessionStorage.getItem(LOOKED_KEY + league));
    return at > 0 && Date.now() - at < LOOK_COUNTS_MS;
  } catch {
    return false;
  }
}

function noteLook(league: string): void {
  try {
    sessionStorage.setItem(LOOKED_KEY + league, String(Date.now()));
  } catch {
    // Storage is off: the page looks again and says nothing more.
  }
}

export function EspnAgain(props: {
  readonly why: EspnOld;
  /** `null` when it isn't known: the button then opens ESPN's own list of leagues. */
  readonly leagueId: string | null;
  readonly onAgain: () => void;
  /** Tests say which; the browser's own answer by default. */
  readonly phone?: boolean;
}): JSX.Element {
  const { why, onAgain } = props;
  const [said, setSaid] = useState("");
  const phone = props.phone ?? onPhone();
  const link =
    (props.leagueId === null ? null : platformLink("espn", props.leagueId)) ??
    "https://fantasy.espn.com/football/";
  const league = props.leagueId ?? "";
  const [vain] = useState(() => lookedInVain(league));
  const look = (): void => {
    noteLook(league);
    onAgain();
  };
  useLookOnReturn(look);
  const send = (): void => {
    void shareLink({ url: link, title: "My league on ESPN", ...sharing() }).then(setSaid);
  };
  return (
    <Empty
      heading={HEADING[why]}
      below={
        phone ? (
          <p class="otl-start-said" role="status">
            {said}
          </p>
        ) : undefined
      }
      action={
        phone
          ? { label: "Send the link to my computer", onClick: send }
          : { label: "Open my league on ESPN", href: link, newTab: true }
      }
      link={{ label: "Look again", onClick: look }}
    >
      {SAYS[why]} Open it on ESPN {phone ? "on the computer" : "in the browser"} that has the
      Handcuff extension, and it is up to date here a few seconds later.
      {maybeOver(new Date())}
      {vain && (
        <span class="otl-again-vain">
          {" "}
          Nothing new came. The extension{phone ? " on your computer" : ""} may need you to sign in
          again: click its button in Chrome.
        </span>
      )}
    </Empty>
  );
}
