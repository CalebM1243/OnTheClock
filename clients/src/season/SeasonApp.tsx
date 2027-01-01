/**
 * Your season as cards (issue #2200): the league chosen on the League page, one card at a
 * time, full screen. Read-only. Nothing is shown before the season is over.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { chosenLeague, loadPlatform } from "../league/choice";
import { useEspnChoice } from "../league/espn-choice";
import { ESPN_HISTORY_404, type LeagueFetch, type Platform } from "../league/load";
import { Loading } from "../league/Loading";
import { teamLabel } from "../league/names";
import { Empty } from "../site/Empty";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import { storyCards } from "./cards";
import { Deck } from "./Deck";
import { loadSeason, type LoadedSeason, type SeasonRead } from "./load";

export interface SeasonAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
}

export const RECAP_HREF = "../league/#recap";
export const NOT_OVER = "Your season isn't over yet";

interface League {
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string;
}

/** The league the League page is on; `null` while ESPN's is looked for, `"none"` without one. */
function useLeague(props: SeasonAppProps, token: string): League | "none" | null {
  const { storage, serverUrl, fetch } = props;
  const platform = loadPlatform(storage);
  const espn = useEspnChoice({ serverUrl, storage, fetch, token, platform });
  if (platform === "espn") {
    if (espn.kind === "looking") return null;
    return espn.kind === "league" ? { platform, leagueId: espn.leagueId, username: "" } : "none";
  }
  const kept = platform === "sleeper" ? chosenLeague(storage, platform) : null;
  return kept === null ? "none" : { platform, leagueId: kept.leagueId, username: kept.username };
}

function useSeason(read: SeasonRead | null, attempt: number): LoadedSeason | null {
  const [loaded, setLoaded] = useState<LoadedSeason | null>(null);
  const { serverUrl, fetch, token, platform, leagueId, username } = read ?? {};
  useEffect(() => {
    setLoaded(null);
    if (read === null) return undefined;
    let live = true;
    void loadSeason(read).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [serverUrl, fetch, token, platform, leagueId, username, attempt]);
  return loaded;
}

/** A page with no cards to show, and why. */
function Said(props: { readonly heading: string; readonly children: string }): JSX.Element {
  return (
    <Empty heading={props.heading} action={{ label: "Open your league", href: RECAP_HREF }}>
      {props.children}
    </Empty>
  );
}

function Body(props: {
  readonly loaded: LoadedSeason;
  readonly storage: TextStore;
  readonly onRetry: () => void;
}): JSX.Element {
  const { loaded } = props;
  if (loaded.kind === "not-over") {
    return <Said heading={NOT_OVER}>The cards open after your league's last game.</Said>;
  }
  if (loaded.kind === "no-team") {
    return <Said heading="Which team is yours?">Pick your team on the League page first.</Said>;
  }
  if (loaded.kind === "stale") return <Said heading="No cards yet">{loaded.message}</Said>;
  // Nothing sent yet, as all through September: no fault, and asking again can't help.
  if (loaded.kind === "problem" && loaded.message === ESPN_HISTORY_404) {
    return (
      <Said heading="No cards yet">
        They open after your league&apos;s last game, once Handcuff has read it on ESPN.
      </Said>
    );
  }
  if (loaded.kind !== "ok") {
    const message = loaded.kind === "problem" ? loaded.message : "";
    return <Problem page what="your season" message={message} onRetry={props.onRetry} />;
  }
  const { input, you } = loaded;
  const cards = storyCards(input, you);
  if (cards.length === 0) {
    return (
      <Said heading="Not enough to go on">
        Too little of your season is known to make cards of.
      </Said>
    );
  }
  const team = input.teamName?.(you) ?? teamLabel(undefined, you);
  return <Deck cards={cards} team={team} season={input.season} storage={props.storage} />;
}

export function SeasonApp(props: SeasonAppProps): JSX.Element {
  const { serverUrl, storage, fetch } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [attempt, setAttempt] = useState(0);
  const league = useLeague(props, token);
  const read = league === null || league === "none" ? null : { serverUrl, fetch, token, ...league };
  const loaded = useSeason(read, attempt);
  const needsKey = loaded?.kind === "needs-key";
  const signedOut = useSignedOut(token, needsKey, league !== "none");
  if (signedOut) {
    const useKey = (key: string): void => {
      saveRemembered(storage, { ...loadRemembered(storage), token: key });
      setToken(key);
    };
    return <SignInPage page="season" wrongKey={needsKey && loaded.wrongKey} onKey={useKey} />;
  }
  return (
    <div class="ots-frame otss-frame">
      <PageHeader page={null} title="Your season" help="season" />
      <div class="ots-page">
        <a class="ot-btn otss-back" href={RECAP_HREF}>
          Back to the recap
        </a>
        {league === "none" && (
          <Said heading="No league yet">Choose your league on the League page first.</Said>
        )}
        {league !== "none" && loaded === null && (
          <Loading shape="card">Reading your season…</Loading>
        )}
        {league !== "none" && loaded !== null && (
          <Body loaded={loaded} storage={storage} onRetry={() => setAttempt((n) => n + 1)} />
        )}
      </div>
      <SiteFooter from="season" />
    </div>
  );
}
