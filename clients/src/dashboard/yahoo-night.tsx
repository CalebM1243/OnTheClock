/**
 * The top of the Draft page for a chosen Yahoo league (#1507): the same card before the
 * draft, and after it the same short cards a Sleeper league gets. One read of the league's
 * settings per look; nothing on a timer but the countdown, which runs in the browser.
 * Loaded only for a Yahoo league.
 */
import { canPractice } from "../site/can-practice";
import type { ComponentChildren, JSX } from "preact";

import type { YahooSetupOut } from "../core/api.gen";
import { keepYahooDay, type DraftDayAsk } from "../league/draft-day";
import { loadYahooSetup, YAHOO_404 } from "../league/load";
import { platformLink } from "../league/platform-link";
import { sameSource } from "../site/league-link";
import { needsYahoo, YAHOO_CONNECT_PAGE } from "../site/problem-words";
import { loadSetup, setupFromYahoo } from "../site/league-setup";
import { rememberRead } from "../site/last-read";
import { useLeftToDo } from "../site/LeftToDoLater";
import { boardFix } from "../site/links-to";
import { DoneCard, weekPlayed, type Done } from "./draft-night";
import { LeadCard } from "./Lobby";
import type { LeagueDetails } from "./lobby-read";
import type { TextStore } from "./remembered";

export type YahooAsk = Omit<DraftDayAsk, "league">;

export interface YahooNight {
  readonly stage: "before" | "after" | "over" | undefined;
  readonly top: JSX.Element;
}

export type LoadYahoo = (
  leagueId: string,
  name: string | undefined,
  token: string,
) => Promise<YahooNight | null>;

/** What can be done before a Yahoo draft, while we can't follow one (#1135 swaps this). */
function Ways({ practice }: { readonly practice: boolean }): JSX.Element {
  return (
    <>
      <p class="otd-espn-how">We can't follow Yahoo drafts live yet.</p>
      <a class="otd-follow-league" href={practice ? "/app/practice/" : "/app/board/"}>
        {practice ? "Practice this draft" : "Look over the players"}
      </a>
      <p class="otd-espn-how otd-taps">
        <a href="/app/cheatsheet/">Cheat sheet</a> ·{" "}
        <a href="/app/practice/#by-hand">Enter picks by hand</a>
      </p>
    </>
  );
}

/** Yahoo asks for this line wherever its data shows. */
function Credit({ id }: { readonly id: string }): JSX.Element {
  return (
    <p class="ots-league-note otd-taps">
      <a
        href={platformLink("yahoo", id) ?? "https://football.fantasysports.yahoo.com/"}
        target="_blank"
        rel="noopener noreferrer"
      >
        Fantasy data provided by Yahoo Fantasy
      </a>
    </p>
  );
}

function Before(props: {
  readonly id: string;
  readonly found: YahooSetupOut;
  readonly details: LeagueDetails;
  readonly storage: TextStore;
}): JSX.Element {
  const { id, found, details, storage } = props;
  const onNow = found.status === "drafting";
  const LeftToDo = useLeftToDo();
  const league = {
    platform: "yahoo",
    leagueId: id,
    name: found.leagueName,
    draftId: null,
    onNow,
    chosen: true,
  } as const;
  return (
    <>
      <LeadCard
        league={league}
        details={details}
        live={
          <Ways
            practice={canPractice({
              teams: found.league.leagueTeams ?? found.league.teams,
              ...(found.league.formatName.includes("dynasty") ? { kind: "dynasty" } : {}),
            })}
          />
        }
        onFollow={() => undefined}
      />
      {onNow || !LeftToDo ? null : (
        <LeftToDo
          storage={storage}
          league={`yahoo:${id}`}
          read={undefined}
          onBoard={(at) => location.assign(at === undefined ? "/app/board/" : boardFix(at))}
        />
      )}
      <Credit id={id} />
    </>
  );
}

/** A card that says why there is nothing to count down to. */
function Said(props: {
  readonly name: string;
  readonly message: string;
  readonly children: ComponentChildren;
}): JSX.Element {
  return (
    <section class="ots-card otl-topcard otd-done otd-wide">
      <h2>{props.name}</h2>
      <p role="status">{props.message}</p>
      {props.children}
    </section>
  );
}

type Got = Awaited<ReturnType<typeof loadYahooSetup>>;

/** The card for a read that failed; none for a page that is as for anyone. */
function unread(got: Exclude<Got, { kind: "ok" }>, name: string): YahooNight | null {
  // Not signed in, Yahoo leagues switched off, or the league is gone.
  if (got.kind === "needs-key" || got.message === YAHOO_404) return null;
  const connect = needsYahoo(got.message);
  const top = (
    <Said name={name} message={got.message}>
      <a class="ot-btn" data-kind="primary" href={connect ? YAHOO_CONNECT_PAGE : "/app/league/"}>
        {connect ? "Connect Yahoo again" : "Open your league"}
      </a>
    </Said>
  );
  return { stage: undefined, top };
}

/** What the card before a draft counts down to and says of the person's spot. A spot typed
 * on the prep pages stands until Yahoo names one. */
function detailsOf(found: YahooSetupOut, start: number | null, typed: number): LeagueDetails {
  return {
    start,
    slot: found.league.slot ?? (typed > 0 ? typed : undefined),
    teams: found.league.teams,
    auction: found.league.draftType === "auction",
    linear: found.league.draftType === "linear",
  };
}

/** The card once the draft is behind the league. */
function after(found: YahooSetupOut, id: string, now: number): YahooNight {
  const done: Done = found.status === "complete" ? "over" : "drafted";
  const played = done === "over" || weekPlayed(now);
  const top = (
    <>
      <DoneCard
        done={done}
        renewed={false}
        name={found.leagueName}
        turnedOut={played ? "/app/league/#draft" : null}
        grade={null}
      />
      <Credit id={id} />
    </>
  );
  return { stage: done === "over" ? "over" : "after", top };
}

/** Read the league, keep what it says for the prep pages, and make its card. */
export async function readYahooNight(
  ask: YahooAsk,
  id: string,
  name: string | undefined,
): Promise<YahooNight | null> {
  const before = loadSetup(ask.storage);
  const got = await loadYahooSetup(ask.fetch, ask.serverUrl, ask.token, id);
  if (got.kind !== "ok") return unread(got, name ?? "Your Yahoo league");
  const found = got.setup;
  const day = keepYahooDay({ ...ask, league: { kind: "yahoo", id } }, before.source, found);
  const patch = setupFromYahoo(found, id);
  const mine = sameSource(before.source, patch.source ?? before.source);
  if (!mine || !before.settingsRead) rememberRead(ask.storage, patch, found.league.drafted);
  if (found.status === "in_season" || found.status === "complete") {
    return after(found, id, ask.now());
  }
  const details = detailsOf(found, day.facts.dateMs, mine ? before.slot : 0);
  const top = <Before id={id} found={found} details={details} storage={ask.storage} />;
  return { stage: "before", top };
}
