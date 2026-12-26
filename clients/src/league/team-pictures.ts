/**
 * Reads the chosen league's team pictures (issue #1454). Sleeper's come from their own
 * answer; ESPN's are part of the list of leagues the server keeps. Anything that fails, is
 * slow or isn't an address we trust leaves the letters.
 */
import { h, type ComponentChildren } from "preact";
import { useEffect, useState } from "preact/hooks";

import { teamPictureUrl } from "../core/team-pictures";
import { TeamPictures } from "../site/team-pictures";
import { chosenEspnLeague } from "./espn-choice";
import { loadEspnLeagues, request, type LeagueFetch, type Platform } from "./load";

const NONE: ReadonlyMap<number, string> = new Map();
const LOAD_MS = 15_000;

/** The server's `{team: reference}` as `team -> address`, the untrusted ones left out. */
export function pictureMap(platform: Platform, pictures: unknown): ReadonlyMap<number, string> {
  if (typeof __OTC_NO_PICTURES__ !== "undefined") return NONE;
  if (typeof pictures !== "object" || pictures === null) return NONE;
  const found = new Map<number, string>();
  for (const [team, ref] of Object.entries(pictures)) {
    const url = teamPictureUrl(platform, ref);
    if (url !== null && /^\d{1,4}$/.test(team)) found.set(Number(team), url);
  }
  return found;
}

/** True in the extension's build, which leaves pictures out altogether. */
declare const __OTC_NO_PICTURES__: boolean | undefined;

export function useTeamPictures(
  props: {
    readonly serverUrl: string;
    readonly storage: { getItem(key: string): string | null };
    readonly fetch: LeagueFetch;
  },
  token: string,
  platform: Platform,
  leagueId: string | null,
  /** Changes when the league does (ESPN's choice is in `storage`). */
  epoch: number,
): ReadonlyMap<number, string> {
  const { serverUrl, storage, fetch } = props;
  const [shown, setShown] = useState<{ key: string; pictures: ReadonlyMap<number, string> }>({
    key: "",
    pictures: NONE,
  });
  const chosen = platform === "espn" ? chosenEspnLeague(storage) : leagueId;
  const key = `${platform}\u0000${chosen ?? ""}\u0000${token}\u0000${epoch}`;
  useEffect(() => {
    let live = true;
    const show = (pictures: unknown): void => {
      if (live) setShown({ key, pictures: pictureMap(platform, pictures) });
    };
    if (platform === "espn") {
      void loadEspnLeagues(fetch, serverUrl, token).then((result) => {
        if (result.kind !== "ok") return;
        const league = result.leagues.find((l) => l.leagueId === chosen) ?? result.leagues[0];
        show(league?.pictures);
      });
    } else if (platform === "sleeper" && chosen !== null) {
      void request<{ kind: "ok"; pictures: unknown }>(
        fetch,
        serverUrl,
        token,
        `/api/v1/sleeper/leagues/${encodeURIComponent(chosen)}/pictures`,
        async (answer) => ({
          kind: "ok",
          pictures:
            answer.status === 200
              ? ((await answer.json()) as { pictures?: unknown } | null)?.pictures
              : null,
        }),
        LOAD_MS,
      ).then((result) => {
        if (result.kind === "ok") show(result.pictures);
      });
    }
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, key]);
  // Another league's pictures are never shown for this one, not for a moment.
  return shown.key === key ? shown.pictures : NONE;
}

/** The League page's pictures, handed to every team disc inside. */
export function LeaguePictures(props: {
  readonly serverUrl: string;
  readonly storage: { getItem(key: string): string | null };
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string | null;
  readonly epoch: number;
  readonly children: ComponentChildren;
}) {
  const { token, platform, leagueId, epoch, children } = props;
  const pictures = useTeamPictures(props, token, platform, leagueId, epoch);
  return h(TeamPictures.Provider, { value: pictures, children });
}
