/** One line in the Week recap, only when a correction changed this matchup (#2220). */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { loadEspnChanges, loadMatchupChange, type Asking } from "./load";
import { espnWords, matchupWords } from "./words";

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

/** The same for an ESPN league: what ESPN changed that week (#2270). */
export function EspnCorrectedLine(
  props: Asking & { readonly leagueId: string; readonly week: number },
): JSX.Element | null {
  const { serverUrl, token, fetch, leagueId, week } = props;
  const [found, setFound] = useState<{ key: string; words: string } | null>(null);
  const key = `${leagueId} ${week}`;
  useEffect(() => {
    let live = true;
    void loadEspnChanges({ serverUrl, token, fetch }).then((read) => {
      if (!live || read.kind !== "ok") return;
      const league = read.value.find((one) => one.leagueId === leagueId);
      const here = league?.changes.filter((change) => change.week === week) ?? [];
      const change = here.find((one) => one.home.mine || one.away?.mine) ?? here[0];
      if (change !== undefined) setFound({ key, words: espnWords(change) });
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
