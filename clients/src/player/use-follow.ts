/** Follow, in a player's view: whether he is followed, and the press that changes it. */
import { useEffect, useState } from "preact/hooks";

import type { Asking } from "../league/find-player";
import { keptFollowed, loadFollowed, onFollowed, setFollowed } from "../league/followed-load";
import { knownPlay } from "../league/kind";
import { chosenLeague } from "../league/load";
import type { LoadedPlayer, PlayerPlace } from "./load";
import { shownAdvice } from "./load-swap";

export interface Follow {
  readonly on: boolean;
  readonly toggle: () => void;
}

export type FollowPlace = Partial<PlayerPlace> & { readonly platform: PlayerPlace["platform"] };

/** Someone to follow: not a player of your own, nor one we have no numbers for. */
function followable(loaded: LoadedPlayer | null): loaded is Extract<LoadedPlayer, { kind: "ok" }> {
  if (loaded?.kind !== "ok") return false;
  const { status, ahead } = loaded.view;
  return status !== "yours" && status !== null && ahead !== null;
}

/** Whether anyone is picked up by hand here: not in a best ball league, nor with pickups off. */
function picksUp(place: PlayerPlace, leagueId: string): boolean {
  const play = knownPlay(place);
  if (play === "best" || play === "settled") return false;
  return shownAdvice(place, leagueId)?.addsOff !== true;
}

/** Whose league to ask about, or null where there is nobody to follow (a prep page, Yahoo). */
function askingFor(place: FollowPlace, loaded: LoadedPlayer | null): Asking | null {
  const { fetch, serverUrl, storage, token, platform } = place;
  if (platform === "yahoo" || fetch === undefined || serverUrl === undefined) return null;
  if (storage === undefined || token === undefined || !followable(loaded)) return null;
  const { leagueId } = loaded;
  if (!picksUp({ fetch, serverUrl, storage, token, platform }, leagueId)) return null;
  const username = platform === "sleeper" ? chosenLeague(storage, platform)?.username : null;
  if (username === undefined) return null;
  return { fetch, serverUrl, token, platform, leagueId, username };
}

export function useFollow(
  place: FollowPlace,
  loaded: LoadedPlayer | null,
  playerId: string,
  /** Told why a press didn't save, or null as a new one starts. */
  onSaved: (why: string | null) => void,
): Follow | null {
  const asking = askingFor(place, loaded);
  const [, setChanged] = useState(0);
  // What the star shows while a press is being saved.
  const [pressed, setPressed] = useState<boolean | null>(null);
  const league = asking === null ? null : `${asking.platform}:${asking.leagueId}`;
  useEffect(() => {
    if (asking === null) return undefined;
    const stop = onFollowed(() => setChanged((n) => n + 1));
    void loadFollowed(asking);
    return stop;
  }, [league]);
  const list = asking === null ? null : keptFollowed(asking);
  if (asking === null || list === null) return null;
  const saved = list.players.some((row) => row.player.playerId === playerId);
  const saving = pressed !== null;
  const on = pressed ?? saved;
  const toggle = (): void => {
    if (saving) return;
    setPressed(!on);
    onSaved(null);
    void setFollowed(asking, playerId, !on).then((why) => {
      setPressed(null);
      if (why !== null) onSaved(why);
    });
  };
  return { on, toggle };
}
