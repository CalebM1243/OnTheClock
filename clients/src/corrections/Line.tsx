/** One line in the Week recap, only when a correction changed this matchup (#2220). */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { loadMatchupChange, type Asking } from "./load";
import { matchupWords } from "./words";

export function CorrectedLine(
  props: Asking & {
    readonly leagueId: string;
    readonly username: string;
    readonly week: number;
  },
): JSX.Element | null {
  const { serverUrl, token, fetch, leagueId, username, week } = props;
  const [found, setFound] = useState<{ key: string; words: string } | null>(null);
  const key = `${leagueId} ${username} ${week}`;
  useEffect(() => {
    let live = true;
    void loadMatchupChange({ serverUrl, token, fetch }, leagueId, username, week).then((read) => {
      // An extra line: any failure leaves it out.
      if (live && read.kind === "ok" && read.value.changed) {
        setFound({ key, words: matchupWords(read.value) });
      }
    });
    return () => {
      live = false;
    };
  }, [serverUrl, token, fetch, key]);
  if (found === null || found.key !== key) return null;
  return (
    <p class="otw-corrected">
      {found.words} <a href="/app/corrections/">Score corrections</a>
    </p>
  );
}
