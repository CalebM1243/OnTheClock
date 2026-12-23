/** The chosen tab's panel, or, for a tab that assumes head-to-head games while the
 * league shown (ESPN, or the Sleeper one picked on the Waivers tab) is a guillotine
 * one, a note saying why it has nothing. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { loadChoice, loadEspnLeagues, loadSleeperGuillotine } from "./load";
import { DRAFT_GATED, DraftGate } from "./DraftGate";
import type { LeagueTab, TabProps } from "./types";
import { ESPN_CHOICE_KEY } from "./Waivers";

export function OpponentsGate(
  props: TabProps & {
    readonly tab?: LeagueTab | undefined;
    readonly onOpen?: ((id: string) => void) | undefined;
  },
): JSX.Element {
  const { tab, onOpen, ...shared } = props;
  const { serverUrl, storage, fetch, token, platform } = shared;
  const check = tab?.needsOpponents === true;
  const sleeperId = platform === "sleeper" ? (loadChoice(storage)?.leagueId ?? null) : null;
  // The answer is kept with the league it was for, so switching never shows a stale note.
  const [found, setFound] = useState<string | null>(null);
  const league = platform === "sleeper" ? `sleeper:${sleeperId}` : "espn";
  useEffect(() => {
    if (!check) return undefined;
    let live = true;
    if (platform === "sleeper") {
      if (sleeperId === null) return undefined;
      void loadSleeperGuillotine(fetch, serverUrl, token, sleeperId).then((guillotine) => {
        if (live) setFound(guillotine ? league : null);
      });
    } else {
      void loadEspnLeagues(fetch, serverUrl, token).then((result) => {
        if (!live || result.kind !== "ok") return;
        const kept = storage.getItem(ESPN_CHOICE_KEY);
        const shown = result.leagues.find((k) => k.leagueId === kept) ?? result.leagues[0];
        setFound(shown?.guillotine === true ? league : null);
      });
    }
    return () => {
      live = false;
    };
  }, [check, tab?.id, league, fetch, serverUrl, token, storage]);
  if (check && found === league) {
    return (
      <p class="ots-status">
        This is a guillotine league: there are no head-to-head games, so {tab.label.toLowerCase()}{" "}
        doesn't apply.
      </p>
    );
  }
  if (tab !== undefined && DRAFT_GATED.has(tab.id)) {
    return (
      <DraftGate {...shared} onOpen={onOpen}>
        {() => tab.panel(shared)}
      </DraftGate>
    );
  }
  return <>{tab?.panel(shared)}</>;
}
