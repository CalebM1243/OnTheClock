/** Headlines on Player news (#3107): under a day's changes, one row for each player, your own
 * first, and what is said once under the whole list. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { HeadlineOut, HeadlinesOut } from "../core/api.gen";
import type { LeagueFetch } from "../league/load";
import { Tap } from "../player/Tap";
import { FoundBy, Headline } from "../ui/Headline";
import { PlayerPic } from "../ui/PlayerPic";
import {
  grouped,
  loadHeadlines,
  merged,
  questions,
  silentWords,
  type Asked,
  type Group,
} from "./headlines";
import { DAYS } from "./load";
import { standing, type Followed, type Standing } from "./mine";

/** The rows of players who are nobody's of yours, in one day, before "Show more". */
const OTHERS = 6;

export interface Read {
  readonly headlines: readonly HeadlineOut[];
  readonly lastRead: string | null;
  /** Where the ones about everybody go on. */
  readonly next: string | null;
}

/** `"off"`, `null` for on its way, `"failed"`. */
export type Headlines = Read | "off" | "failed" | null;

const askedOf = (followed: Followed): readonly Asked[] => [
  ...followed.leagues.flatMap((l) => (l.mine === undefined ? [] : [l.mine])),
  { platform: "sleeper", ids: [...followed.listed] },
];

/** The newest about everybody, and a week's about the players you follow. */
export function useHeadlines(
  at: { readonly fetch: LeagueFetch; readonly serverUrl: string },
  token: string,
  followed: Followed | null,
) {
  const { fetch, serverUrl } = at;
  const [held, setHeld] = useState<Headlines>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (followed === null) return undefined;
    let live = true;
    const asks = [{ days: DAYS }, ...questions(askedOf(followed), DAYS)];
    void Promise.all(asks.map((ask) => loadHeadlines(fetch, serverUrl, token, ask))).then(
      ([all = null, ...yours]) => {
        if (!live) return;
        if (all === "off") return void setHeld("off");
        const found = [all, ...yours].filter(
          (got): got is HeadlinesOut => typeof got === "object" && got !== null,
        );
        if (found.length === 0) return void setHeld("failed");
        setHeld({
          headlines: merged(...found.map((got) => got.headlines)),
          lastRead: found[0]?.lastRead ?? null,
          next: all?.next ?? null,
        });
      },
    );
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, followed]);
  const earlier = async (read: Read): Promise<void> => {
    if (read.next === null || busy) return;
    setBusy(true);
    const got = await loadHeadlines(fetch, serverUrl, token, { days: DAYS, before: read.next });
    setBusy(false);
    // Not read: the button stays, to press again.
    if (got === null || got === "off") return;
    setHeld({ ...read, headlines: merged(read.headlines, got.headlines), next: got.next });
  };
  return { held, busy, earlier };
}

export type Told = Group<Standing>;

/** What each player's name was in, your own first in each day. */
export function toldOf(
  headlines: readonly HeadlineOut[],
  followed: Followed,
  mine: boolean,
): readonly Told[] {
  return grouped(headlines, (player) => standing({ ...player, known: true }, followed))
    .filter((g) => !mine || g.at.rank === 0)
    .sort((a, b) => b.day.localeCompare(a.day) || a.at.rank - b.at.rank);
}

function Row(props: { readonly told: Told; readonly now: number }): JSX.Element | null {
  const [open, setOpen] = useState(false);
  const { player, at, headlines } = props.told;
  const [first, ...rest] = headlines;
  if (first === undefined) return null;
  const whose = at.rank === 0 ? (at.yoursLast ? "Yours last season" : "Yours") : "On your list";
  const more = `${rest.length} more`;
  return (
    <li class="ot-taps">
      <Tap player={player} pic={<PlayerPic source="sleeper" player={player} />} />
      <span class="ot-news-words">
        <Headline headline={first} now={props.now}>
          {at.rank < 2 && (
            <>
              <b>{whose}</b> ·{" "}
            </>
          )}
        </Headline>
        {open && rest.map((h) => <Headline key={h.url} headline={h} now={props.now} />)}
        {rest.length > 0 && (
          <button
            type="button"
            class="ot-head-more"
            aria-expanded={open}
            aria-label={open ? undefined : `${more} about ${player.name}`}
            onClick={() => setOpen(!open)}
          >
            {open ? "Show less" : more}
          </button>
        )}
      </span>
    </li>
  );
}

/** One day's, under its changes. */
export function DayHeadlines(props: {
  readonly told: readonly Told[];
  readonly now: number;
}): JSX.Element | null {
  const [all, setAll] = useState(false);
  const yours = props.told.filter((t) => t.at.rank < 2);
  const others = props.told.slice(yours.length);
  const left = all ? 0 : others.length - OTHERS;
  // One or two more take no more room than the button would.
  const shown = left > 2 ? [...yours, ...others.slice(0, OTHERS)] : props.told;
  if (props.told.length === 0) return null;
  return (
    <>
      <h3 class="ot-news-heads">Headlines</h3>
      <ul>
        {shown.map((told) => (
          <Row key={told.player.playerId} told={told} now={props.now} />
        ))}
      </ul>
      {left > 2 && (
        <button type="button" class="ot-head-more" onClick={() => setAll(true)}>
          Headlines about {left} more players
        </button>
      )}
    </>
  );
}

/** Under the list: the way further back, whether the source has gone quiet, and its name. */
export function HeadlinesFoot(props: {
  readonly read: Read;
  readonly now: number;
  readonly busy: boolean;
  readonly onEarlier: (() => void) | null;
}): JSX.Element {
  const silent = silentWords(props.read.lastRead, props.now);
  return (
    <div class="ot-news-foot">
      {props.onEarlier !== null && (
        <button type="button" class="ot-btn" data-busy={props.busy} onClick={props.onEarlier}>
          Earlier headlines
        </button>
      )}
      {silent !== null && <p role="status">{silent}</p>}
      {props.read.headlines.length > 0 && (
        <p>
          <FoundBy />
        </p>
      )}
    </div>
  );
}
