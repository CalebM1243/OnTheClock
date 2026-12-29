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
import { PlayerOpener, Tap, type TapPlayer } from "../player/Tap";
import { LeagueBar } from "../site/LeagueBar";
import { boardFormat, type LeagueSetup } from "../site/league-setup";
import { loadSetupWithLeague } from "../site/league-link";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { PlayerPic } from "../ui/PlayerPic";
import { SiteFooter } from "../ui/SiteNav";
import { StatusTag } from "../ui/StatusTag";
import { Star, StarContext, TagsContext } from "../ui/tags";
import { loadRookies, type LoadedRookies } from "./load";
import { chartWords, inOrder, movedWords, pointsWords, whereWords, type Order } from "./words";

export interface RookiesProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: BoardFetch;
}

function asTap(player: Rookie, days: number | null): TapPlayer {
  const tiles = [
    { name: "Our rank", value: player.valueRank === null ? "" : String(player.valueRank) },
    { name: "Average pick", value: player.adp === null ? "" : player.adp.toFixed(0) },
    { name: "Projected points", value: player.points === null ? "" : player.points.toFixed(0) },
    { name: "Depth chart", value: player.depth === null ? "" : String(player.depth) },
    { name: "NFL draft pick", value: player.draftPick === null ? "" : String(player.draftPick) },
  ].filter((t) => t.value !== "");
  const note = movedWords(player, days);
  return {
    playerId: player.playerId,
    name: player.name,
    position: player.position,
    team: player.team,
    facts: note === "" ? { tiles } : { tiles, note },
  };
}

function Row(props: {
  readonly player: Rookie;
  readonly days: number | null;
  readonly notes: NotesState;
}): JSX.Element {
  const { player, days, notes } = props;
  const note = notes.byId.get(player.playerId);
  const tags = new Map(note === undefined ? [] : [[player.playerId, note]]);
  const extra = [pointsWords(player), movedWords(player, days)].filter((w) => w !== "");
  return (
    <li class="otr-row ot-taps">
      <Tap player={asTap(player, days)} pic={<PlayerPic player={player} source="sleeper" />} />
      <div class="otr-main">
        <p class="otr-name">
          <b>{player.name}</b>{" "}
          <small>
            <span class="op-pos" data-pos={player.position}>
              {player.position}
            </span>{" "}
            {player.team ?? "no club"}
          </small>{" "}
          {player.injury !== null && <StatusTag status={player.injury} />}
        </p>
        <p class="otr-where">{whereWords(player)}</p>
        {extra.length > 0 && <p class="otr-extra">{extra.join(" · ")}</p>}
      </div>
      <TagsContext.Provider value={tags}>
        <Star playerId={player.playerId} name={player.name} />
      </TagsContext.Provider>
    </li>
  );
}

function Seg<T extends string>(props: {
  readonly label: string;
  readonly chosen: T;
  readonly choices: readonly (readonly [T, string])[];
  readonly onChoose: (choice: T) => void;
}): JSX.Element {
  return (
    <div class="ot-seg otr-seg" role="group" aria-label={props.label}>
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

/** The list, filtered and in the chosen order. */
function Listed(props: { readonly list: RookiesOut; readonly notes: NotesState }): JSX.Element {
  const { list, notes } = props;
  const [position, setPosition] = useState("all");
  const [order, setOrder] = useState<Order>("rank");
  const all = [...list.players, ...list.unnumbered];
  const present = POSITIONS.filter((p) => all.some((r) => r.position === p));
  const here = (r: Rookie): boolean => position === "all" || r.position === position;
  const players = inOrder(list.players.filter(here), order);
  const later = list.unnumbered.filter(here);
  const rows = (of: readonly Rookie[]): JSX.Element => (
    <ul class="ots-card otr-list">
      {of.map((p) => (
        <Row key={p.playerId} player={p} days={list.adpDays} notes={notes} />
      ))}
    </ul>
  );
  return (
    <section aria-labelledby="otr-head">
      <h2 id="otr-head" data-page-heading>
        {list.lastSeason ? "Last season's rookies" : `${list.season} rookies`}
      </h2>
      {list.lastSeason && <p class="otr-note">The new list isn't in yet.</p>}
      {list.adpSeason && (
        <p class="otr-note">Average picks are from early {list.adpSeason} drafts.</p>
      )}
      <Seg
        label="Position"
        chosen={position}
        choices={[["all", "All"], ...present.map((p) => [p, p] as const)]}
        onChoose={setPosition}
      />
      <Seg
        label="Order by"
        chosen={order}
        choices={[
          ["rank", "Our rank"],
          ["adp", "Average pick"],
        ]}
        onChoose={setOrder}
      />
      {players.length === 0 && later.length === 0 && <p class="ots-status">No rookies here.</p>}
      {players.length > 0 && rows(players)}
      {later.length > 0 && (
        <>
          <h3 class="otr-later">No numbers yet</h3>
          {rows(later)}
        </>
      )}
      <p class="otr-note">
        Our rank and the average pick count every player, as in a one-year league. The Board ranks
        rookies among themselves, for a rookie draft.
      </p>
      <p class="otr-note">
        <a class="otr-board" href="/app/board/">
          Open the Board
        </a>
      </p>
      <p class="otr-note">{chartWords(list)}</p>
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
        <PageHeader page="rookies" line="Where this year's rookies stand, and where they go." />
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
