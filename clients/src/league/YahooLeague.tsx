/**
 * What our numbers leave out of a Yahoo league (docs/YAHOO_SEASON.md). Player names are other
 * people's text: shown as text only. Choosing a Yahoo league is in YahooChooser.tsx.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { loadYahooNotes, type LeagueFetch, type YahooNotes } from "./load";
import { plural } from "./plural";

/** "Ann Lee, Bo Ray and 3 more" */
function namesText(names: readonly string[]): string {
  const shown = names.slice(0, 3);
  const rest = names.length - shown.length;
  if (rest > 0) return `${shown.join(", ")} and ${rest} more`;
  const last = shown[shown.length - 1] ?? "";
  return shown.length < 2 ? last : `${shown.slice(0, -1).join(", ")} and ${last}`;
}

/** What our numbers leave out of this league, "" when nothing. */
export function leftOutText(notes: Omit<YahooNotes, "name">): string {
  const { unmatched, scoringNotRead } = notes;
  return [
    unmatched.length === 0
      ? ""
      : `We have no numbers for ${namesText(unmatched)}, so ${unmatched.length === 1 ? "he counts" : "they count"} as 0 here.`,
    scoringNotRead === 0
      ? ""
      : `${plural(scoringNotRead, "scoring rule")} of your league ${scoringNotRead === 1 ? "isn't" : "aren't"} in our numbers.`,
  ]
    .filter((part) => part !== "")
    .join(" ");
}

/** Under every tab of a Yahoo league: what our numbers leave out of it, if anything. */
export function YahooLeftOut(props: {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly leagueId: string;
  /** Yahoo's name for the league, once it is read. */
  readonly onName: (name: string) => void;
}): JSX.Element | null {
  const { serverUrl, fetch, token, leagueId } = props;
  const onName = useRef(props.onName);
  onName.current = props.onName;
  const [notes, setNotes] = useState<YahooNotes | null>(null);
  useEffect(() => {
    let live = true;
    setNotes(null);
    void loadYahooNotes(fetch, serverUrl, token, leagueId).then((found) => {
      if (!live) return;
      setNotes(found);
      if (found !== null && found.name !== "") onName.current(found.name);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, leagueId]);
  const left = notes === null ? "" : leftOutText(notes);
  return left === "" ? null : (
    <p class="otl-yahoo" role="note">
      {left}
    </p>
  );
}
