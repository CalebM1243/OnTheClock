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
import { useCallback, useEffect, useState } from "preact/hooks";

import type { OfferOut, OffersOut, Status } from "../core/api.gen";
import { headingOnceKept } from "../site/AgainButton";
import { More } from "./More";
import { Figure, TeamRow, toneOf } from "./TeamRow";
import { Swap, teamNumber } from "./TradePieces";
import type { LeagueFetch, Platform } from "./load";
import { loadTradeOffers, markTradeOffer, signed, undoTradeOffer } from "./trade-load";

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
  /** Both say whether it was kept. */
  readonly mark: (entry: MarkEntry, status: Status) => Promise<boolean>;
  readonly undo: (id: string) => Promise<boolean>;
}

interface Env {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
}

/** `readFor`: the person's team, to read their offers here; null while the ideas, which
 * bring them, are read instead. */
export function useOffers(env: Env, readFor: string | null): OffersState {
  const { serverUrl, fetch, token, platform, leagueId } = env;
  const [offers, setOffers] = useState<OffersOut | null>(null);
  const [version, setVersion] = useState(0);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => {
    if (readFor === null) return;
    let live = true;
    void loadTradeOffers(fetch, serverUrl, token, platform, leagueId, readFor).then((r) => {
      // Without them there are no offer buttons, and nothing else changes.
      if (live && r !== null) setOffers(r);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, readFor, version]);
  const done = useCallback((r: { readonly kind: string }, message?: string): boolean => {
    if (r.kind === "ok") {
      setProblem(null);
      setVersion((n) => n + 1);
    } else {
      setProblem(message ?? "That couldn't be saved. Try again.");
    }
    return r.kind === "ok";
  }, []);
  return {
    offers,
    version,
    problem,
    seen: setOffers,
    mark: (entry, status) =>
      markTradeOffer(fetch, serverUrl, token, platform, leagueId, {
        ...entry,
        gives: [...entry.gives],
        gets: [...entry.gets],
        status,
      }).then((r) => done(r, r.kind === "problem" ? r.message : undefined)),
    undo: (id) =>
      undoTradeOffer(fetch, serverUrl, token, platform, leagueId, id).then((r) =>
        done(r, r.kind === "problem" ? r.message : undefined),
      ),
  };
}

/** A marked idea leaves the list, and its two buttons with it: the keyboard goes on from the
 * heading of the ideas. */
function markIdea(event: Event, kept: Promise<boolean>): void {
  headingOnceKept(event.currentTarget as HTMLElement, kept);
}

/** In "Your offers" an answer or "Undo" takes its own button away. The list's heading stays,
 * unless the last offer is taken back: then the page's does. */
function markOffer(event: Event, kept: Promise<boolean>, last = false): void {
  const button = event.currentTarget as HTMLElement;
  headingOnceKept(button, kept, last ? null : button.closest(".otl-offers"));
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
        class="ot-btn"
        aria-label={`I offered this: ${what}`}
        onClick={(event) => markIdea(event, state.mark(entry, "offered"))}
      >
        I offered this
      </button>
      <button
        type="button"
        class="ot-btn"
        data-kind="quiet"
        aria-label={`Not interested: ${what}`}
        onClick={(event) => markIdea(event, state.mark(entry, "not_interested"))}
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
export function OffersPanel(props: { readonly state: OffersState }): JSX.Element | null {
  const { state } = props;
  const offers = state.offers;
  if (offers === null || !hasOffers(state)) return null;
  return (
    <section class="ots-card otl-offers" aria-labelledby="otl-offers-title">
      <h2 id="otl-offers-title">Your offers</h2>
      {state.problem !== null && (
        <p class="otd-problem" role="alert">
          {state.problem}
        </p>
      )}
      <ul class="otl-offer-list">
        {offers.offers.map((o) => (
          <Offer key={o.id} offer={o} state={state} only={offers.offers.length === 1} />
        ))}
      </ul>
      <More label="How offers are kept">
        <p>
          Only what you tell us: nothing is sent to your league. An offer you made turns into "They
          accepted" by itself when the trade shows up on both rosters.
        </p>
      </More>
    </section>
  );
}

/** One marked trade: whom, how it stands, the two sides, and what can still be said. */
function Offer(props: {
  readonly offer: OfferOut;
  readonly state: OffersState;
  /** The only one in the list, which goes with it. */
  readonly only: boolean;
}): JSX.Element {
  const { offer: o, state } = props;
  return (
    <li>
      <div class="otl-half-team">
        <TeamRow
          team={teamNumber(o.teamId)}
          name={o.label}
          right={
            // The number kept with an offer that wasn't judged left a player out.
            [...o.gives, ...o.gets].some((p) => p.unrated === true) ? (
              <span class="otl-team-sub">Not judged</span>
            ) : (
              <Figure tone={toneOf(o.yourWeekly)} under="a week planned">
                {signed(o.yourWeekly)}
              </Figure>
            )
          }
        >
          <span class="otl-team-sub">
            Week {o.week}. {STATUS_TEXT[o.status]}
          </span>
        </TeamRow>
      </div>
      <Swap gives={o.gives} gets={o.gets} />
      <div class="otl-mark">
        {o.status === "offered" && (
          <>
            <button
              type="button"
              class="ot-btn"
              onClick={(event) => markOffer(event, state.mark(entryOf(o), "accepted"))}
            >
              They accepted
            </button>
            <button
              type="button"
              class="ot-btn"
              onClick={(event) => markOffer(event, state.mark(entryOf(o), "refused"))}
            >
              They said no
            </button>
          </>
        )}
        <button
          type="button"
          class="ot-btn"
          data-kind="quiet"
          onClick={(event) => markOffer(event, state.undo(o.id), props.only)}
        >
          Undo
        </button>
      </div>
    </li>
  );
}
