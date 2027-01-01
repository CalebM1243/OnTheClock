/**
 * "Rookies" (issue #2146): this year's rookies for a one-year league, with their club, place
 * on its depth chart, NFL draft pick, our rank and the average pick. The star puts one on
 * your list, the same list the Board keeps.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { useNotes, type NotesState } from "../board/use-notes";
import type { Rookie, RookiesOut } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { BoardFetch } from "../board/load";
import { Loading } from "../league/Loading";
import { PlayerOpener } from "../player/Tap";
import { oneOf, record, useKept, yesNo } from "../site/keep-choice";
import { LeagueBar } from "../site/LeagueBar";
import { boardFormat, type LeagueSetup } from "../site/league-setup";
import { loadSetupWithLeague } from "../site/league-link";
import { PicksCredit } from "../site/PicksCredit";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import { StarContext } from "../ui/tags";
import { loadRookies, type LoadedRookies } from "./load";
import { Players, useWide } from "./Players";
import { arrow, pressed, type Sorting } from "./sorting";
import { chartWords, inOrder, SHORT_WORDS, type Order } from "./words";

export interface RookiesProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: BoardFetch;
}

function Seg<T extends string>(props: {
  readonly label: string;
  readonly class?: string;
  readonly chosen: T;
  readonly choices: readonly (readonly [T, string])[];
  readonly onChoose: (choice: T) => void;
}): JSX.Element {
  return (
    <div class={`ot-seg otr-seg ${props.class ?? ""}`} role="group" aria-label={props.label}>
      {props.choices.map(([id, words]) => (
        <button
          key={id}
          type="button"
          aria-pressed={props.chosen === id}
          onClick={() => props.onChoose(id)}
        >
          {words}
        </button>
      ))}
    </div>
  );
}

const POSITIONS = ["QB", "RB", "WR", "TE", "K", "DEF"] as const;
const AT_POSITION = oneOf<string>("all", ...POSITIONS);
const FIRST_SORTING: Sorting = { order: "rank", reversed: false };
const ORDERS = oneOf(...(Object.keys(SHORT_WORDS) as Order[]));

function keptSorting(value: unknown): Sorting | undefined {
  const order = ORDERS(record(value)?.order);
  const reversed = yesNo(record(value)?.reversed);
  return order === undefined || reversed === undefined ? undefined : { order, reversed };
}

function Filters(props: {
  readonly present: readonly string[];
  readonly position: string;
  readonly onPosition: (position: string) => void;
  readonly sorting: Sorting;
  readonly onOrder: (order: Order) => void;
  readonly wide: boolean;
}): JSX.Element {
  const { sorting } = props;
  return (
    <>
      <Seg
        label="Position"
        chosen={props.position}
        choices={[["all", "All"], ...props.present.map((p) => [p, p] as const)]}
        onChoose={props.onPosition}
      />
      {/* On a laptop the table's own column heads order it. */}
      {!props.wide && (
        <Seg
          label="Order by"
          class="otr-order"
          chosen={sorting.order}
          choices={(Object.keys(SHORT_WORDS) as Order[]).map((order) => [
            order,
            order === sorting.order
              ? `${SHORT_WORDS[order]} ${arrow(sorting)}`
              : SHORT_WORDS[order],
          ])}
          onChoose={props.onOrder}
        />
      )}
    </>
  );
}

function Notes(props: { readonly list: RookiesOut }): JSX.Element {
  return (
    <>
      <p class="otr-note">
        Our rank and the average pick count every player, as in a one-year league. The Board ranks
        rookies among themselves, for a rookie draft.
      </p>
      <p class="otr-note">
        <a class="otr-board" href="/app/board/">
          Open the Board
        </a>
      </p>
      <p class="otr-note">{chartWords(props.list)}</p>
    </>
  );
}

/** The list, filtered and in the chosen order. */
function Listed(props: { readonly list: RookiesOut; readonly notes: NotesState }): JSX.Element {
  const { list, notes } = props;
  const [position, setPosition] = useKept<string>("rookies.position", AT_POSITION, "all");
  const [sorting, setSorting] = useKept("rookies.sorting", keptSorting, FIRST_SORTING);
  const wide = useWide();
  const all = [...list.players, ...list.unnumbered];
  const present = POSITIONS.filter((p) => all.some((r) => r.position === p));
  const here = (r: Rookie): boolean => position === "all" || r.position === position;
  const players = inOrder(list.players.filter(here), sorting.order, sorting.reversed);
  const later = inOrder(list.unnumbered.filter(here), sorting.order, sorting.reversed);
  const onOrder = (order: Order): void => setSorting((now) => pressed(now, order));
  const shared = { days: list.adpDays, charts: list.depthDate !== null, notes, wide, sorting };
  const title = list.lastSeason ? "Last season's rookies" : `${list.season} rookies`;
  return (
    <section aria-labelledby="otr-head">
      <div class="otr-top">
        <h2 id="otr-head" data-page-heading>
          {title}
        </h2>
        <Filters
          present={present}
          position={position}
          onPosition={setPosition}
          sorting={sorting}
          onOrder={onOrder}
          wide={wide}
        />
      </div>
      {list.lastSeason && <p class="otr-note">The new list isn't in yet.</p>}
      {list.adpSeason && (
        <p class="otr-note">Average picks are from early {list.adpSeason} drafts.</p>
      )}
      {players.length === 0 && later.length === 0 && <p class="ots-status">No rookies here.</p>}
      {players.length + later.length > 0 && (
        <Players {...shared} players={players} later={later} onOrder={onOrder} label={title} />
      )}
      <PicksCredit from={list.picksFrom} class="otr-note" />
      <Notes list={list} />
    </section>
  );
}

/** The list for this scoring and number of teams; `null` while it is on its way. */
function useRookies(
  props: RookiesProps,
  token: string,
  setup: LeagueSetup,
  attempt: number,
): LoadedRookies | null {
  const { serverUrl, fetch } = props;
  const { scoring, teams } = boardFormat(setup);
  const [loaded, setLoaded] = useState<LoadedRookies | null>(null);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadRookies(fetch, serverUrl, token, { scoring, teams }).then((answer) => {
      if (live) setLoaded(answer);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, scoring, teams, attempt]);
  return loaded;
}

export function RookiesApp(props: RookiesProps): JSX.Element {
  const { storage, serverUrl, fetch } = props;
  const wide = useWide();
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [setup, setSetup] = useState<LeagueSetup>(() => loadSetupWithLeague(storage));
  const [attempt, setAttempt] = useState(0);
  const loaded = useRookies(props, token, setup, attempt);
  const notes = useNotes(props, token, attempt);
  const signedOut = useSignedOut(token, loaded?.kind === "needs-key");
  if (signedOut) {
    const useKey = (key: string): void => {
      saveRemembered(storage, { ...loadRemembered(storage), token: key });
      setSetup(loadSetupWithLeague(storage));
      setToken(key);
    };
    const wrong = loaded?.kind === "needs-key" && loaded.wrongKey;
    return <SignInPage page="rookies" wrongKey={wrong} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PlayerOpener platform="sleeper">
        {/* A phone leaves the line out, so three rookies fit on its first screen. */}
        <PageHeader
          page="rookies"
          line={wide ? "Where this year's rookies stand, and where they go." : undefined}
        />
        <LeagueBar
          setup={setup}
          onChange={setSetup}
          storage={storage}
          serverUrl={serverUrl}
          token={token}
          fetch={fetch}
        />
        {loaded === null && <Loading shape="rows">Listing the rookies…</Loading>}
        {loaded?.kind === "ok" && (
          <StarContext.Provider value={notes.star}>
            <Listed list={loaded.list} notes={notes} />
          </StarContext.Provider>
        )}
        {notes.problem !== "" && (
          <p class="otd-problem" role="alert">
            {notes.problem}
          </p>
        )}
        {loaded !== null && loaded.kind !== "ok" && (
          <Problem
            page
            what="the rookies"
            message={"message" in loaded ? loaded.message : "Try again in a few minutes."}
            onRetry={() => setAttempt((n) => n + 1)}
          />
        )}
        <SiteFooter />
      </PlayerOpener>
    </div>
  );
}
