/**
 * "Trades worth offering": the server's suggestions for the person's team
 * (docs/TRADES.md, "Trade ideas" and "Trade ideas on ESPN leagues"). Each opens in the
 * analyzer with both sides filled in. Nothing is ever sent to the league.
 *
 * The wording must stay honest about what was measured: the gain comes partly out of
 * the other team, so no idea is ever said to help both, and nothing says how likely it
 * is to be accepted.
 */
import { plainProblem } from "../site/Problem";
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { TradeIdeaOut, TradeIdeasOut, TradeLeagueOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import type { LeagueFetch, Platform } from "./load";
import {
  IDEAS_TIMEOUT_MS,
  loadTradeIdeas,
  signed,
  type LoadedTradeIdeas,
  type NamedPlayer,
} from "./trade-load";
import { CalmMark } from "./calm";
import { Loading } from "./Loading";
import { NeedsKey } from "./NeedsKey";
import { More } from "./More";
import { siteName } from "./platform-link";
import { Figure, TeamRow, toneOf } from "./TeamRow";
import { hasOffers, MarkButtons, OffersPanel, type OffersState } from "./TradeOffers";
import { names, Swap, teamNumber } from "./TradePieces";
import {
  KeepThese,
  NoneNarrowed,
  PositionRow,
  positionsOf,
  useNarrowed,
  useThin,
  type Asked,
  type Narrowed,
} from "./TradeWants";

export interface TradeIdeasProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  /** The person's own team. */
  readonly teamId: string;
  /** The league's teams: the person's players to keep, and the positions to ask for. */
  readonly league: TradeLeagueOut;
  /** Where the players kept are remembered. */
  readonly storage?: TextStore | undefined;
  /** Fills the analyzer's two sides with this idea. */
  readonly onOpen: (idea: TradeIdeaOut) => void;
  /** What the person marked: an idea marked here is not looked up again. */
  readonly offers: OffersState;
  /** A player the person asked offers for; null: the usual ideas. */
  readonly named: NamedPlayer | null;
  /** A position asked for on "Teams". */
  readonly asks?: Asked | undefined;
  /** Back to the usual ideas. */
  readonly onUnname: () => void;
  /** Whether trade ideas are shown at all here (the person can ask for one player then). */
  readonly onAvailable: (available: boolean) => void;
}

/** The ideas for the person's team (or for the named player), and a way to look again. */
function useIdeas(props: TradeIdeasProps, asked: Narrowed): [LoadedTradeIdeas | null, () => void] {
  const { serverUrl, fetch, token, platform, leagueId, teamId } = props;
  const { seen, version } = props.offers;
  const { named, onAvailable } = props;
  const [loaded, setLoaded] = useState<LoadedTradeIdeas | null>(null);
  const [attempt, setAttempt] = useState(0);
  const { wants } = asked;
  const keep = asked.keep.join(",");
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadTradeIdeas(
      fetch,
      serverUrl,
      token,
      platform,
      leagueId,
      teamId,
      IDEAS_TIMEOUT_MS,
      named,
      wants,
      keep === "" ? [] : keep.split(","),
    ).then((r) => {
      if (!live) return;
      setLoaded(r);
      // A failed read says nothing about the league: stay here, with "Look again".
      onAvailable(r.kind !== "ok" || !r.found.hidden);
      if (r.kind === "ok" && r.found.offers !== undefined) seen(r.found.offers);
    });
    return () => {
      live = false;
    };
  }, [
    fetch,
    serverUrl,
    token,
    platform,
    leagueId,
    teamId,
    attempt,
    version,
    seen,
    named,
    onAvailable,
    wants,
    keep,
  ]);
  return [loaded, () => setAttempt((n) => n + 1)];
}

/** Said before a reason that doesn't say what it is the reason for ("The regular season is
 * nearly over."). One that names the ideas ("Trade ideas start in week 3") stands alone. */
export const NO_IDEAS = "No trade ideas right now.";
export function whyNoIdeas(why: string): string {
  return /trade ideas/i.test(why) ? why : `${NO_IDEAS} ${why}`;
}

/** No ideas here (after the deadline, the last weeks, dynasty). They were asked for, so why
 * there are none is said, and the person's open offers still need their answers. */
function NoIdeas(props: {
  readonly why: string | null | undefined;
  readonly offers: OffersState;
}): JSX.Element {
  const { why, offers } = props;
  const reason = useRef<HTMLParagraphElement>(null);
  // The heading or button that had the focus is gone with the ideas: it goes on to the reason.
  useEffect(() => {
    if (document.activeElement === document.body) reason.current?.focus();
  }, []);
  return (
    <div aria-live="polite">
      {typeof why === "string" && (
        <p ref={reason} tabIndex={-1} class="otl-note">
          {whyNoIdeas(why)}
        </p>
      )}
      {hasOffers(offers) && <OffersPanel state={offers} />}
    </div>
  );
}

/** Before there is an answer to show: still looking, a key to give, or what went wrong. */
function Waiting(props: {
  readonly loaded: LoadedTradeIdeas | null;
  readonly onAgain: () => void;
}): JSX.Element | null {
  const { loaded, onAgain } = props;
  if (loaded === null) {
    return <Loading onAgain={onAgain}>Looking through every team's roster…</Loading>;
  }
  if (loaded.kind === "ok") return null;
  if (loaded.kind === "needs-key") return <NeedsKey wrongKey={loaded.wrongKey} />;
  return (
    <>
      <p class="otd-problem" role="alert">
        {plainProblem(loaded.message).sentence}
      </p>
      <button type="button" class="ot-btn" onClick={onAgain}>
        Look again
      </button>
    </>
  );
}

/** What the ideas can be narrowed to, and what they are narrowed to now. */
function useChoices(props: TradeIdeasProps) {
  const { platform, league, teamId, named } = props;
  const players = league.teams.find((t) => t.teamId === teamId)?.players ?? [];
  const narrowed = useNarrowed({
    storage: props.storage,
    league: `${platform}:${props.leagueId}`,
    players,
    named: named !== null,
    asks: props.asks,
  });
  return { players, narrowed, ...positionsOf(league, useThin(props), teamId) };
}

/** The position row (not beside a named player) and "Keep these". */
function Choices(props: {
  readonly offered: ReturnType<typeof positionsOf>["offered"];
  readonly thin: ReturnType<typeof positionsOf>["thin"];
  readonly players: TradeLeagueOut["teams"][number]["players"];
  readonly narrowed: ReturnType<typeof useNarrowed>;
  readonly named: boolean;
}): JSX.Element {
  const { narrowed } = props;
  return (
    <>
      {!props.named && (
        <PositionRow
          offered={props.offered}
          thin={props.thin}
          wants={narrowed.wants}
          onPick={narrowed.setWants}
        />
      )}
      <KeepThese players={props.players} kept={narrowed.keep} onKeep={narrowed.setKeep} />
    </>
  );
}

export function TradeIdeas(props: TradeIdeasProps): JSX.Element | null {
  const { platform, named } = props;
  const { players, offered, thin, narrowed } = useChoices(props);
  const [loaded, retry] = useIdeas(props, narrowed);
  if (loaded?.kind === "ok" && loaded.found.hidden) {
    return <NoIdeas why={loaded.found.unavailable} offers={props.offers} />;
  }
  return (
    <section class="otl-offers-found" aria-labelledby="otl-ideas-title" aria-live="polite">
      <h2 id="otl-ideas-title" tabIndex={-1} data-page-heading>
        {named === null ? "Trades worth offering" : `Offers for ${named.name}`}
      </h2>
      {named !== null && (
        <button type="button" class="ot-btn" onClick={props.onUnname}>
          Back to the usual ideas
        </button>
      )}
      {!(loaded?.kind === "ok" && loaded.found.unavailable !== null) && (
        <Choices
          offered={offered}
          thin={thin}
          players={players}
          narrowed={narrowed}
          named={named !== null}
        />
      )}
      <Waiting loaded={loaded} onAgain={retry} />
      {loaded?.kind === "ok" && (
        <Found
          found={loaded.found}
          platform={platform}
          onOpen={props.onOpen}
          offers={props.offers}
          named={named}
          asked={narrowed}
          onClear={narrowed.clear}
        />
      )}
      <OffersPanel state={props.offers} />
    </section>
  );
}

function Found(props: {
  readonly found: TradeIdeasOut;
  readonly platform: Platform;
  readonly onOpen: (idea: TradeIdeaOut) => void;
  readonly offers: OffersState;
  readonly named: NamedPlayer | null;
  readonly asked: Narrowed;
  readonly onClear: () => void;
}): JSX.Element {
  const { found, named, asked } = props;
  const narrowed = asked.wants !== null || asked.keep.length > 0;
  if (found.unavailable !== null) return <p>{found.unavailable}</p>;
  if (found.ideas.length === 0) {
    if (named === null && narrowed) return <NoneNarrowed asked={asked} onClear={props.onClear} />;
    return named === null ? (
      <div class="ots-card otl-week otl-flat">
        <div class="otl-calm">
          <CalmMark />
          <p>No trade looks worth offering this week.</p>
        </div>
      </div>
    ) : (
      <p>
        No offer for {named.name} passes our checks: each one hurts you, costs them more than 2
        points a week, or doesn't look like trades people make.
      </p>
    );
  }
  return (
    <>
      <p class="otl-team-sub">
        We can't tell whether yours will be accepted. Nothing is sent to your league.
      </p>
      <ol class="otl-ideas">
        {found.ideas.map((idea, index) => (
          <Idea
            key={`${idea.teamId}:${idea.gives.map((p) => p.playerId).join(",")}:${idea.gets
              .map((p) => p.playerId)
              .join(",")}`}
            idea={idea}
            first={index === 0}
            onOpen={props.onOpen}
            offers={props.offers}
            week={found.week}
          />
        ))}
      </ol>
      <Trust found={found} platform={props.platform} named={named !== null} narrowed={narrowed} />
    </>
  );
}

/** How far to trust the ideas, folded under them. */
function Trust(props: {
  readonly found: TradeIdeasOut;
  readonly platform: Platform;
  readonly named: boolean;
  readonly narrowed: boolean;
}): JSX.Element {
  return (
    <More label="How good are these ideas?">
      <p>These look like trades managers have made.</p>
      {props.narrowed && !props.named && (
        <p>
          The test numbers below are for the best ideas overall. Ideas narrowed to a position or
          around players you keep weren't tested that way.
        </p>
      )}
      {props.named ? (
        <p>
          Offers for a player you name gained about half a point a week in tests, less than the
          ideas we pick, and that gain isn't proven. The points beside an idea are our estimate, not
          a promise.
        </p>
      ) : (
        <p>
          The points beside an idea are our estimate for one week, marked down like the points on a
          trade you check. They aren't a promise. In tests on past seasons the first idea gained its
          user about 1.5 points a week (about two thirds of what was planned) and cost the other
          team about 1, and about 1 time in 4 it cost the user more than 2. Trust the second and
          third ideas less: they were only checked on the same seasons we built this from. There
          they gained about 1.3 and 2 points and cost the other team about 1 and 1.5. The tests
          worked much like this page, but not exactly.
        </p>
      )}
      {props.found.ideas.some((i) => i.tendency !== null) && (
        <p>
          "More likely to trade" and "Less likely to trade" are the likeliest and least likely third
          of the league by trades and moves so far this season. Managers like that made 1.4 and 0.7
          times the average team's trades later on. It says who to ask, not who will say yes, and it
          changes none of the ideas above.
        </p>
      )}
      <p>
        Most accepted offers are accepted fast: about 7 in 10 within a day and 19 in 20 within
        three. After three days, try another offer.
      </p>
      {(props.platform === "espn" || props.platform === "yahoo") && (
        <p>
          The test numbers above come from Sleeper leagues. On {siteName(props.platform)} leagues
          this was only tested on made-up leagues. Ideas are for redraft leagues. The analyzer
          values players its own way, so it may show a different gain.
        </p>
      )}
    </More>
  );
}

/** One idea as a card: whom to ask and what it is worth to you, the two sides, and one tap
 * to check it. */
function Idea(props: {
  readonly idea: TradeIdeaOut;
  /** The best idea carries the amber button. */
  readonly first: boolean;
  readonly onOpen: (idea: TradeIdeaOut) => void;
  readonly offers: OffersState;
  readonly week: number;
}): JSX.Element {
  const { idea } = props;
  const what = `${names(idea.gives)} for ${names(idea.gets)}`;
  return (
    <li class="ots-card otl-idea">
      <div class="otl-half-team">
        <TeamRow
          team={teamNumber(idea.teamId)}
          name={idea.label}
          right={
            <Figure tone={toneOf(idea.yourWeekly)} under="a week for you">
              {signed(idea.yourWeekly)}
            </Figure>
          }
        >
          {idea.tendency !== null && <span class="otl-team-sub">{idea.tendency}</span>}
        </TeamRow>
      </div>
      <Swap gives={idea.gives} gets={idea.gets} />
      <p class="otl-team-sub">
        For them: {signed(idea.theirWeekly)} points a week.
        {idea.drops.length > 0 && ` You'd have to drop ${names(idea.drops)} to fit your roster.`}
      </p>
      <div class="otl-idea-do">
        <button
          type="button"
          class="ot-btn"
          data-kind={props.first ? "primary" : undefined}
          aria-label={`Check this trade: ${what}`}
          onClick={() => props.onOpen(idea)}
        >
          Check this trade
        </button>
        <MarkButtons
          state={props.offers}
          what={what}
          entry={{
            teamId: idea.teamId,
            label: idea.label,
            gives: idea.gives.map((p) => p.playerId),
            gets: idea.gets.map((p) => p.playerId),
            week: props.week,
            yourWeekly: idea.yourWeekly,
            theirWeekly: idea.theirWeekly,
          }}
        />
      </div>
    </li>
  );
}
