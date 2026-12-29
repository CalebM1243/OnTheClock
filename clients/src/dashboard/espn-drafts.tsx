/**
 * The account's ESPN drafts, as the extension on their computer is following them
 * (`GET /api/v1/espn/feeds/mine`), so a phone can pick one up with a tap.
 *
 * Asked every `LOOK_EVERY_MS` while the page is looked at, one request at a time, each
 * given up after `REQUEST_MS`. After `LOOK_FOR_MS` it stops until asked to look again.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { GetExtension, useHasExtension } from "../ui/GetExtension";

import { ESPN_FEED_ID } from "../core/ids";
import { checkServerUrl } from "../core/server-url";
import type { LeagueKind } from "./league-kind";

export const LOOK_EVERY_MS = 15_000;
export const LOOK_FOR_MS = 30 * 60_000;
export const REQUEST_MS = 10_000;
/** A typed access key is asked about once it has stopped changing. */
const SETTLE_MS = 600;
const SHOWN = 8;

export interface EspnDraft {
  readonly feedId: string;
  readonly leagueName: string | null;
  readonly teams: number;
  readonly slot: number | null;
  readonly picks: number;
}

export type ReadFeeds = (
  url: string,
  init: { headers: Record<string, string>; signal: AbortSignal },
) => Promise<{ readonly ok: boolean; readonly status: number; json(): Promise<unknown> }>;

const isCount = (value: unknown): value is number => Number.isInteger(value) && Number(value) >= 0;

/** The server's answer, checked; null when it is not one. */
export function readDrafts(body: unknown): EspnDraft[] | null {
  const feeds = (body as { feeds?: unknown } | null)?.feeds;
  if (!Array.isArray(feeds)) return null;
  const out: EspnDraft[] = [];
  for (const entry of (feeds as unknown[]).slice(0, SHOWN)) {
    const feed = (entry ?? {}) as Record<string, unknown>;
    const { feedId, leagueName, teams, slot, picks } = feed;
    if (typeof feedId !== "string" || !ESPN_FEED_ID.test(feedId)) return null;
    if (!isCount(teams) || !isCount(picks)) return null;
    out.push({
      feedId,
      leagueName: typeof leagueName === "string" && leagueName !== "" ? leagueName : null,
      teams,
      picks,
      slot: isCount(slot) && slot >= 1 && slot <= 64 ? slot : null,
    });
  }
  return out;
}

const browserRead: ReadFeeds = (url, init) =>
  fetch(url, { ...init, credentials: "same-origin", cache: "no-store" });

interface Found {
  /** Null until the server has answered (or if it won't take the key). */
  readonly drafts: readonly EspnDraft[] | null;
  readonly stopped: boolean;
  /** The first look is over, however it went. */
  readonly asked: boolean;
}

/** Look now and then while `url` is set; returns what was found and "look again". */
function useDrafts(url: string | null, token: string, read: ReadFeeds): [Found, () => void] {
  const [found, setFound] = useState<Found>({ drafts: null, stopped: false, asked: false });
  const [round, setRound] = useState(0);
  useEffect(() => {
    setFound({ drafts: null, stopped: false, asked: false });
    if (url === null) return undefined;
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let asking: AbortController | null = null;
    const until = Date.now() + LOOK_FOR_MS;
    const looked = (): void => {
      if (live) setFound((was) => ({ ...was, asked: true }));
    };
    const look = async (): Promise<void> => {
      clearTimeout(timer);
      if (!live || asking !== null || document.visibilityState === "hidden") return;
      if (Date.now() >= until) {
        setFound((was) => ({ ...was, stopped: true }));
        return;
      }
      const controller = new AbortController();
      asking = controller;
      const late = setTimeout(() => controller.abort(), REQUEST_MS);
      let refused = false;
      try {
        const headers: Record<string, string> =
          token === "" ? {} : { Authorization: `Bearer ${token}` };
        const answer = await read(url, { headers, signal: controller.signal });
        refused = answer.status === 401 || answer.status === 403;
        const drafts = answer.ok ? readDrafts(await answer.json()) : null;
        if (live && drafts !== null) setFound({ drafts, stopped: false, asked: true });
        if (live && refused) setFound({ drafts: null, stopped: false, asked: true });
      } catch {
        // Offline or given up on: what was found stays, and the next look tries again.
      } finally {
        clearTimeout(late);
        asking = null;
        looked();
      }
      // A key the server won't take does not become right by asking again.
      if (live && !refused) timer = setTimeout(() => void look(), LOOK_EVERY_MS);
    };
    const shown = (): void => void look();
    timer = setTimeout(() => void look(), token === "" ? 0 : SETTLE_MS);
    document.addEventListener("visibilitychange", shown);
    return () => {
      live = false;
      clearTimeout(timer);
      asking?.abort();
      document.removeEventListener("visibilitychange", shown);
    };
  }, [url, token, read, round]);
  return [found, () => setRound((was) => was + 1)];
}

const UNSEEN = { visibility: "hidden" } as const;

/** No draft to follow: how one comes to show up here. */
function NoDraft(props: { readonly league?: LeagueKind; readonly onEspn?: boolean }): JSX.Element {
  const has = useHasExtension();
  const whose =
    props.onEspn === true || props.league?.platform === "espn"
      ? "Your ESPN draft"
      : "In an ESPN league? Your draft";
  return (
    <p>
      {props.league?.platform === "espn" && props.league.read ? (
        "Your ESPN draft appears here when you open the draft room on your computer."
      ) : (
        <>
          {whose} shows up here{has ? "." : " once our Chrome extension is on your computer."}
          <GetExtension linkOnly />
        </>
      )}
    </p>
  );
}

export function EspnDrafts(props: {
  readonly serverUrl: string;
  readonly token: string;
  /** Signed in, or a key typed: there is someone to ask for. */
  readonly ready: boolean;
  readonly read: ReadFeeds | undefined;
  readonly onFollow: (draft: EspnDraft) => void;
  /** The league this browser has chosen, if known: an ESPN league that was read has the
   * extension already. */
  readonly league?: LeagueKind;
  /** The chosen league is on Sleeper: only an ESPN draft that is live is worth a line here,
   * not how to get one to show (#1832). */
  readonly quiet?: boolean;
  /** ESPN is the site this browser's league is on: no need to ask. */
  readonly onEspn?: boolean;
  /** The key was here when the page opened: keep the line's place while the answer is out,
   * so what is under it does not move when it arrives (#1920). */
  readonly hold?: boolean;
}): JSX.Element | null {
  const checked = checkServerUrl(props.serverUrl);
  const url = props.ready && checked.ok ? `${checked.url}/api/v1/espn/feeds/mine` : null;
  const [{ drafts, stopped, asked }, again] = useDrafts(
    url,
    props.token,
    props.read ?? browserRead,
  );
  if (drafts === null) {
    const wait = props.hold === true && props.quiet !== true && url !== null && !asked;
    return wait ? (
      <section class="otd-espn" aria-hidden="true" style={UNSEEN}>
        <NoDraft {...props} />
      </section>
    ) : null;
  }
  if (props.quiet === true && drafts.length === 0) return null;
  return (
    <section class="otd-espn" aria-live="polite">
      {drafts.length === 0 ? (
        <NoDraft {...props} />
      ) : (
        <>
          <h2>Your ESPN draft is live. Follow it</h2>
          {drafts.map((draft) => (
            <button type="button" key={draft.feedId} onClick={() => props.onFollow(draft)}>
              {draft.leagueName ?? "ESPN draft"}
              <small>
                {draft.teams} teams, {draft.picks} {draft.picks === 1 ? "pick" : "picks"} made
              </small>
            </button>
          ))}
        </>
      )}
      {stopped ? (
        <button type="button" onClick={again}>
          Look again
        </button>
      ) : null}
    </section>
  );
}
