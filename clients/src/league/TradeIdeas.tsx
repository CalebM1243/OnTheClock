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
import { useEffect, useState } from "preact/hooks";

import type { TradeIdeaOut, TradeIdeasOut, TradePlayerOut } from "../core/api.gen";
import type { LeagueFetch, Platform } from "./load";
import {
  IDEAS_TIMEOUT_MS,
  loadTradeIdeas,
  signed,
  type LoadedTradeIdeas,
  type NamedPlayer,
} from "./trade-load";
import { Loading } from "./Loading";
import { hasOffers, MarkButtons, OffersPanel, type OffersState } from "./TradeOffers";

export interface TradeIdeasProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  /** The person's own team. */
  readonly teamId: string;
  /** Fills the analyzer's two sides with this idea. */
  readonly onOpen: (idea: TradeIdeaOut) => void;
  /** What the person marked: an idea marked here is not looked up again. */
  readonly offers: OffersState;
  /** A player the person asked offers for; null: the usual ideas. */
  readonly named: NamedPlayer | null;
  /** Back to the usual ideas. */
  readonly onUnname: () => void;
  /** Whether trade ideas are shown at all here (the person can ask for one player then). */
  readonly onAvailable: (available: boolean) => void;
}

/** The ideas for the person's team (or for the named player), and a way to look again. */
function useIdeas(props: TradeIdeasProps): [LoadedTradeIdeas | null, () => void] {
  const { serverUrl, fetch, token, platform, leagueId, teamId } = props;
  const { seen, version } = props.offers;
  const { named, onAvailable } = props;
  const [loaded, setLoaded] = useState<LoadedTradeIdeas | null>(null);
  const [attempt, setAttempt] = useState(0);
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
    ).then((r) => {
      if (!live) return;
      setLoaded(r);
      onAvailable(r.kind === "ok" && !r.found.hidden);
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
  ]);
  return [loaded, () => setAttempt((n) => n + 1)];
}

export function TradeIdeas(props: TradeIdeasProps): JSX.Element | null {
  const { platform, named } = props;
  const [loaded, retry] = useIdeas(props);
  if (loaded?.kind === "ok" && loaded.found.hidden) {
    // No ideas here (after the deadline, the last weeks, dynasty): the person's open
    // offers still need their answers.
    if (!hasOffers(props.offers)) return null;
    return (
      <div class="ots-card" aria-live="polite">
        <OffersPanel state={props.offers} alone />
      </div>
    );
  }
  return (
    <section class="ots-card" aria-labelledby="otl-ideas-title" aria-live="polite">
      <h2 id="otl-ideas-title">
        {named === null ? "Trades worth offering" : `Offers for ${named.name}`}
      </h2>
      {named !== null && (
        <button type="button" class="otl-analyze" onClick={props.onUnname}>
          Back to the usual ideas
        </button>
      )}
      {loaded === null && <Loading onAgain={retry}>Looking through every team's roster…</Loading>}
      {loaded !== null && loaded.kind !== "ok" && (
        <>
          <p class="otd-problem" role="alert">
            {loaded.kind === "needs-key"
              ? "Enter your access key on the Waivers tab first."
              : plainProblem(loaded.message).sentence}
          </p>
          <button type="button" class="otl-analyze" onClick={retry}>
            Look again
          </button>
        </>
      )}
      {loaded?.kind === "ok" && (
        <Found
          found={loaded.found}
          platform={platform}
          onOpen={props.onOpen}
          offers={props.offers}
          named={named}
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
}): JSX.Element {
  const { found, named } = props;
  if (found.unavailable !== null) return <p>{found.unavailable}</p>;
  if (found.ideas.length === 0) {
    return named === null ? (
      <p>No trade looks worth offering this week.</p>
    ) : (
      <p>
        No offer for {named.name} passes our checks: each one hurts you, costs them more than 2
        points a week, or doesn't look like trades people make.
      </p>
    );
  }
  return (
    <>
      <p>
        These look like trades managers have made. We can't tell whether yours will be accepted.
        Nothing is sent to your league.
      </p>
      <ol class="otl-ideas">
        {found.ideas.map((idea) => (
          <Idea
            key={`${idea.teamId}:${idea.gives.map((p) => p.playerId).join(",")}:${idea.gets
              .map((p) => p.playerId)
              .join(",")}`}
            idea={idea}
            onOpen={props.onOpen}
            offers={props.offers}
            week={found.week}
          />
        ))}
      </ol>
      {named !== null ? (
        <p class="otl-note">
          Offers for a player you name gained about half a point a week in tests, less than the
          ideas we pick, and that gain isn't proven. Planned numbers are in the analyzer's own
          points, not a promise.
        </p>
      ) : (
        <p class="otl-note">
          Planned numbers are points a week by the analyzer's own value, scaled like its points, not
          a promise. In tests on past seasons the first idea gained its user about 1.5 points a week
          (about two thirds of what was planned) and cost the other team about 1, and about 1 time
          in 4 it cost the user more than 2. The second and third ideas were only checked on the
          data the method was tuned on: they gained about 1.3 and 2 points and cost the other team
          about 1 and 1.5. All of this was measured in a similar setting to this page, not an
          identical one.
        </p>
      )}
      {found.ideas.some((i) => i.tendency !== null) && (
        <p class="otl-note">
          "More likely to trade" and "Less likely to trade" are the likeliest and least likely third
          of the league by trades and moves so far this season. Managers like that made 1.4 and 0.7
          times the average team's trades later on. It says who to ask, not who will say yes, and it
          changes none of the ideas above.
        </p>
      )}
      <p class="otl-note">
        Most accepted offers are accepted fast: about 7 in 10 within a day and 19 in 20 within
        three. After three days, try another offer.
      </p>
      {props.platform === "espn" && (
        <p class="otl-note">
          The test numbers above come from Sleeper leagues. On ESPN leagues this was only tested on
          made-up leagues. Ideas are for redraft leagues. The analyzer values players its own way,
          so it may show a different gain.
        </p>
      )}
    </>
  );
}

function Idea(props: {
  readonly idea: TradeIdeaOut;
  readonly onOpen: (idea: TradeIdeaOut) => void;
  readonly offers: OffersState;
  readonly week: number;
}): JSX.Element {
  const { idea } = props;
  return (
    <li class="otl-trade-side">
      <p>
        Offer <strong>{names(idea.gives)}</strong> to {idea.label} for{" "}
        <strong>{names(idea.gets)}</strong>
      </p>
      {idea.drops.length > 0 && (
        <p class="otl-why">You'd have to drop {names(idea.drops)} to fit your roster.</p>
      )}
      <p class="otl-trade-meta">
        Planned: {signed(idea.yourWeekly)} points a week for you, {signed(idea.theirWeekly)} for
        them
      </p>
      {idea.tendency !== null && (
        <p class="otl-trade-meta otl-tend">
          {idea.label}: {idea.tendency}
        </p>
      )}
      <button
        type="button"
        class="otl-analyze"
        aria-label={`Open in the analyzer: ${names(idea.gives)} for ${names(idea.gets)}`}
        onClick={() => props.onOpen(idea)}
      >
        Open in the analyzer
      </button>
      <MarkButtons
        state={props.offers}
        what={`${names(idea.gives)} for ${names(idea.gets)}`}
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
    </li>
  );
}

function names(players: readonly TradePlayerOut[]): string {
  return players.map((p) => p.name).join(" and ");
}
