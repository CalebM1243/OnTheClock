/**
 * What "Switch league" opens (issue #1472): every league of the person from every site, a
 * tap away, and "Add a league" for the chooser with its sites, username and link. The list
 * is the one "Your leagues" reads, so it opens at once the second time. Loaded only when it
 * is wanted (more-loader.tsx). League names are other people's text: shown as text only.
 */
import { AgainButton } from "../site/AgainButton";
import type { JSX } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";

import { rememberPlatform } from "../site/league-link";
import { Icon } from "../site/Icon";
import { TeamDisc } from "../site/TeamDisc";
import { leagueKey, type MyLeague, type MyLeagues } from "./all-leagues";
import { useMyLeagues } from "./AllLeagues";
import { OldRead } from "./LeagueBar";
import { LeagueChooser, type ChooserProps } from "./LeagueChooser";
import { ESPN_CHOICE_KEY, type Platform } from "./load";
import { Loading } from "./Loading";
import { siteName } from "./platform-link";

export function Switcher(props: ChooserProps): JSX.Element {
  const { mine, again } = useMyLeagues({ ...props, now: props.now ?? Date.now });
  const [adding, setAdding] = useState(false);
  const chooser = useRef<HTMLDivElement>(null);
  useCounted(props.onListed, mine);
  // "Add a league" is gone with the list: a person on a keyboard goes on in the chooser.
  useLayoutEffect(() => {
    const box = chooser.current;
    const first = box?.querySelector<HTMLElement>('[aria-pressed="true"]');
    if (adding)
      (first ?? box?.querySelector<HTMLElement>("button"))?.focus({ preventScroll: true });
  }, [adding]);
  if (mine === null) return <Loading shape="rows">Looking for your leagues…</Loading>;
  // Nothing to list, or a key is wanted: the chooser says why and asks for what it needs.
  const nothing = (mine.leagues.length === 0 && mine.failed.length === 0) || mine.needsKey !== null;
  // The name in use is filled in, not searched: the list above already has its leagues.
  if (adding || nothing) {
    return (
      <div ref={chooser}>
        <LeagueChooser
          {...props}
          choice={nothing ? props.choice : null}
          savedUser={props.choice?.username ?? props.savedUser}
        />
      </div>
    );
  }
  return <Leagues {...props} mine={mine} again={again} onAdd={() => setAdding(true)} />;
}

/** The list raises what is known of how many leagues there are (league-count.ts). */
function useCounted(onListed: ChooserProps["onListed"], mine: MyLeagues | null): void {
  useEffect(() => {
    if (mine === null) return;
    const playing = new Map<Platform, number>();
    for (const league of mine.leagues.filter((l) => !l.over)) {
      playing.set(league.platform, (playing.get(league.platform) ?? 0) + 1);
    }
    for (const [site, count] of playing) onListed?.(site, count);
  }, [mine]);
}

/** The league this page is reading now, as a key of the list. */
function openKey(props: ChooserProps, leagues: readonly MyLeague[]): string {
  const { platform, choice, storage } = props;
  if (platform === "sleeper") return `sleeper:${choice?.leagueId ?? ""}`;
  const first = leagues.find((l) => l.platform === "espn")?.leagueId;
  return `espn:${storage.getItem(ESPN_CHOICE_KEY) ?? first ?? ""}`;
}

/** Make a league the chosen one, on whichever site it is. */
function pick(props: ChooserProps, league: MyLeague): void {
  const { platform, leagueId, name, username } = league;
  rememberPlatform(props.storage, platform);
  if (platform === "espn") props.onEspn(leagueId);
  else props.onSleeper({ leagueId, name, username: username ?? "" });
}

function Leagues(
  props: ChooserProps & {
    readonly mine: MyLeagues;
    readonly again: () => void;
    readonly onAdd: () => void;
  },
): JSX.Element {
  const { mine } = props;
  const box = useRef<HTMLDivElement>(null);
  const current = openKey(props, mine.leagues);
  // Focus goes into the list, on the open league, unless the person has moved on.
  useEffect(() => {
    const active = document.activeElement;
    if (active !== null && active !== document.body && !active.matches("dialog, [aria-controls]"))
      return;
    const row =
      box.current?.querySelector<HTMLElement>('[aria-pressed="true"]') ??
      box.current?.querySelector<HTMLElement>("button");
    row?.focus({ preventScroll: true });
  }, []);
  const row = (league: MyLeague, i: number): JSX.Element => {
    const open = leagueKey(league) === current;
    const teams = league.teams === null ? "" : `${league.teams} teams`;
    return (
      <li key={leagueKey(league)}>
        <button type="button" aria-pressed={open} onClick={() => pick(props, league)}>
          <TeamDisc team={i + 1} name={league.name} plain />
          <span class="otl-team-words">
            <span class="otl-league-name">{league.name}</span>
            <span class="otl-league-meta">
              {[siteName(league.platform), teams, open ? "open now" : ""]
                .filter((part) => part !== "")
                .join(" · ")}
            </span>
          </span>
          <Icon name="chevron-right" />
        </button>
        {league.readAt !== null && (
          <OldRead readAt={league.readAt} now={props.now} ended={league.ended} />
        )}
      </li>
    );
  };
  const playing = mine.leagues.filter((l) => !l.over);
  const ended = mine.leagues.filter((l) => l.over);
  return (
    <div class="otl-chooser" ref={box}>
      {playing.length > 0 && (
        <ul class="otl-leagues" aria-label="Your leagues">
          {playing.map(row)}
        </ul>
      )}
      <CouldNot mine={mine} again={props.again} />
      {ended.length > 0 && (
        <details class="otl-more" open={playing.length === 0 ? true : undefined}>
          <summary>
            {ended.length === 1 ? "1 finished league" : `${ended.length} finished leagues`}
          </summary>
          <ul class="otl-leagues" aria-label="Your finished leagues">
            {ended.map(row)}
          </ul>
        </details>
      )}
      <button type="button" class="ot-btn" data-add-league onClick={props.onAdd}>
        <Icon name="plus" size={18} /> Add a league
      </button>
    </div>
  );
}

/** A site that can't be read says so in a line, under the leagues that could. */
function CouldNot(props: { readonly mine: MyLeagues; readonly again: () => void }): JSX.Element {
  const { failed } = props.mine;
  return (
    <>
      {failed.map((site) => (
        <p key={site} class="otd-problem" role="alert">
          Couldn't read your {siteName(site)} leagues.{" "}
          <AgainButton what={site} kind="quiet" onClick={props.again} />
        </p>
      ))}
    </>
  );
}
