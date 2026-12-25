/**
 * What the person says they did with a trade idea (docs/TRADES.md, "Remembering offers"):
 * "I offered this", "Not interested", and the short "Your offers" list with "They
 * accepted", "They said no" and "Undo". The app never sends an offer to the league: this
 * only remembers what the person tells it, so the same idea isn't shown again and, over a
 * season, so there is something to learn about how often offers are accepted.
 *
 * The buttons exist only for a signed-in account on a server that keeps them
 * (`offers.available`).
 */
import type { JSX } from "preact";
import { useCallback, useState } from "preact/hooks";

import type { OfferOut, OffersOut, Status } from "../core/api.gen";
import { Pic } from "./pics";
import type { LeagueFetch, Platform } from "./load";
import { markTradeOffer, signed, undoTradeOffer } from "./trade-load";

/** The idea or trade being marked: the person's team gives `gives` for `gets`. */
export interface MarkEntry {
  readonly teamId: string;
  readonly label: string;
  readonly gives: readonly string[];
  readonly gets: readonly string[];
  readonly week: number;
  readonly yourWeekly: number;
  readonly theirWeekly: number;
}

export interface OffersState {
  readonly offers: OffersOut | null;
  /** Changes when a mark changes: the ideas are looked up again without what is marked. */
  readonly version: number;
  readonly problem: string | null;
  /** The ideas call brought the person's offers. */
  readonly seen: (offers: OffersOut) => void;
  readonly mark: (entry: MarkEntry, status: Status) => void;
  readonly undo: (id: string) => void;
}

interface Env {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
}

export function useOffers(env: Env): OffersState {
  const { serverUrl, fetch, token, platform, leagueId } = env;
  const [offers, setOffers] = useState<OffersOut | null>(null);
  const [version, setVersion] = useState(0);
  const [problem, setProblem] = useState<string | null>(null);
  const done = useCallback((r: { readonly kind: string }, message?: string): void => {
    if (r.kind === "ok") {
      setProblem(null);
      setVersion((n) => n + 1);
    } else {
      setProblem(message ?? "That couldn't be saved. Try again.");
    }
  }, []);
  return {
    offers,
    version,
    problem,
    seen: setOffers,
    mark: (entry, status): void => {
      void markTradeOffer(fetch, serverUrl, token, platform, leagueId, {
        ...entry,
        gives: [...entry.gives],
        gets: [...entry.gets],
        status,
      }).then((r) => done(r, r.kind === "problem" ? r.message : undefined));
    },
    undo: (id): void => {
      void undoTradeOffer(fetch, serverUrl, token, platform, leagueId, id).then((r) =>
        done(r, r.kind === "problem" ? r.message : undefined),
      );
    },
  };
}

/** "I offered this" and "Not interested" for one idea or analyzed trade. */
export function MarkButtons(props: {
  readonly state: OffersState;
  readonly entry: MarkEntry;
  readonly what: string;
}): JSX.Element | null {
  const { state, entry, what } = props;
  if (state.offers?.available !== true) return null;
  return (
    <div class="otl-mark">
      <button
        type="button"
        class="otl-small"
        aria-label={`I offered this: ${what}`}
        onClick={() => state.mark(entry, "offered")}
      >
        I offered this
      </button>
      <button
        type="button"
        class="otl-small"
        aria-label={`Not interested: ${what}`}
        onClick={() => state.mark(entry, "not_interested")}
      >
        Not interested
      </button>
    </div>
  );
}

const STATUS_TEXT: Record<Status, string> = {
  offered: "You offered this. No answer yet.",
  accepted: "They accepted.",
  refused: "They said no.",
  not_interested: "You weren't interested.",
};

function names(players: OfferOut["gives"]): string {
  return players.length === 0 ? "nothing" : players.map((p) => p.name).join(" and ");
}

/** Each player's small picture and name, "nothing" when the side is empty. */
function Side(props: { readonly players: OfferOut["gives"] }): JSX.Element {
  return (
    <strong>
      {props.players.map((p) => (
        <Pic key={p.playerId} player={p} size="s" />
      ))}
      {names(props.players)}
    </strong>
  );
}

function entryOf(o: OfferOut): MarkEntry {
  return {
    teamId: o.teamId,
    label: o.label,
    gives: o.gives.map((p) => p.playerId),
    gets: o.gets.map((p) => p.playerId),
    week: o.week,
    yourWeekly: o.yourWeekly,
    theirWeekly: o.theirWeekly,
  };
}

/** Whether there is anything to show in the list: an account that keeps offers, with a
 * mark to answer or a message about saving one. */
export function hasOffers(state: OffersState): boolean {
  const offers = state.offers;
  if (offers === null || !offers.available) return false;
  return offers.offers.length > 0 || state.problem !== null;
}

/** The short list of what the person marked in this league. It shows whether or not the
 * ideas do: an offer still open after the trade deadline still needs its answer. */
export function OffersPanel(props: {
  readonly state: OffersState;
  /** Alone in its own card, so the title is a section heading. */
  readonly alone?: boolean;
}): JSX.Element | null {
  const { state } = props;
  const Title = props.alone === true ? "h2" : "h3";
  const offers = state.offers;
  if (offers === null || !hasOffers(state)) return null;
  return (
    <section class="otl-offers" aria-labelledby="otl-offers-title">
      <Title id="otl-offers-title">Your offers</Title>
      <p class="otl-note">
        Only what you tell us: nothing is sent to your league. An offer you made turns into "They
        accepted" by itself when the trade shows up on both rosters.
      </p>
      {state.problem !== null && (
        <p class="otd-problem" role="alert">
          {state.problem}
        </p>
      )}
      <ul class="otl-ideas">
        {offers.offers.map((o) => (
          <li key={o.id} class="otl-trade-side">
            <p>
              <Side players={o.gives} /> to {o.label} for <Side players={o.gets} />
            </p>
            <p class="otl-trade-meta">
              Week {o.week}. Planned: {signed(o.yourWeekly)} points a week for you,{" "}
              {signed(o.theirWeekly)} for them. {STATUS_TEXT[o.status]}
            </p>
            <div class="otl-mark">
              {o.status === "offered" && (
                <>
                  <button
                    type="button"
                    class="otl-small"
                    onClick={() => state.mark(entryOf(o), "accepted")}
                  >
                    They accepted
                  </button>
                  <button
                    type="button"
                    class="otl-small"
                    onClick={() => state.mark(entryOf(o), "refused")}
                  >
                    They said no
                  </button>
                </>
              )}
              <button type="button" class="otl-small" onClick={() => state.undo(o.id)}>
                Undo
              </button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
