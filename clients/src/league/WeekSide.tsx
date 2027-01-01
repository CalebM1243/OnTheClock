/**
 * Under the starters on a wide This week (#2952): your players' news, next week's opponent
 * and your place. Each is read after the page is drawn, by what other pages already read, and
 * is missing when it has nothing to say or its read fails. They are shown in that order until
 * this column is about as long as the other. Nothing here is new advice.
 */
import type { JSX } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";

import type { LuckTeamOut, NewsOut, PlayoffOdds, TransactionCard } from "../core/api.gen";
import { ordinal } from "../core/ordinal";
import { changeWords } from "../site/change-words";
import { Tap } from "../player/Tap";
import { ownersOf } from "../teams/owners";
import { loadNews } from "../today/load";
import { standing } from "../today/mine";
import { dayTitle } from "../today/words";
import { unwatched } from "./gone-watch";
import type { LeagueFetch, Platform } from "./load";
import { standingsOrder } from "./live-standings";
import { teamLabelFor } from "./names";
import { percent } from "./oddsChart";
import { readSeason, type SeasonRead } from "./season-read";
import { gamesBehind } from "./Standings";
import { loadTradeLeague } from "./trade-load";
import type { TabProps } from "./types";

export interface WeekSideProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly storage: TabProps["storage"];
  readonly leagueId: string;
  readonly username: string | null;
  readonly now: () => number;
  /** The week the page is about. */
  readonly week: number;
  /** A guillotine league has no games or standings. */
  readonly survival: boolean;
  /** Players a job already names: their injury news is said there. */
  readonly inJobs: ReadonlySet<string>;
  readonly onOpen: (id: string) => void;
}

/** How far past the other column a card may end (the issue's measure). */
const SLACK = 200;
const NEWEST = 3;

/** With the cards' own script, so the page's first one holds none of it. */
const CSS = `
.otl-later { display: flex; flex-direction: column; gap: var(--ot-space-4); }
.otl-later:empty { display: none; }
.otl-later [hidden] { display: none; }
.otl-later .ots-card { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otl-later :is(h2, p, ul) { margin: 0; }
.otl-later ul { list-style: none; padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otl-later li { display: flex; align-items: center; gap: var(--ot-space-3); }
.otl-later .otl-ways { display: flex; flex-wrap: wrap; gap: 0 var(--ot-space-4); }
.ots-frame .otl-way { display: inline-flex; align-items: center; min-height: var(--ot-control); padding: 0; border: 0; background: none; color: var(--ot-link); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; text-decoration: none; }
`;

interface News {
  readonly today: string;
  readonly rows: readonly NewsOut[];
}

/** The newest news of the players on your team. */
export function yourNews(
  rows: readonly NewsOut[],
  yours: (row: NewsOut) => boolean,
  inJobs: ReadonlySet<string>,
): readonly NewsOut[] {
  return rows
    .filter(yours)
    .map((row) => ({
      ...row,
      facts: row.facts.filter((f) => f.kind !== "injury" || !inJobs.has(row.name)),
    }))
    .filter((row) => row.facts.length > 0)
    .sort((a, b) => b.day.localeCompare(a.day))
    .slice(0, NEWEST);
}

async function readNews(props: WeekSideProps): Promise<News | null> {
  const { fetch, serverUrl, token, platform, leagueId, username } = props;
  const [got, rosters] = await Promise.all([
    loadNews(fetch, serverUrl, token),
    loadTradeLeague(fetch, serverUrl, token, platform, leagueId, username),
  ]);
  if (got.kind !== "ok" || rosters.kind !== "ok") return null;
  const followed = {
    leagues: [{ name: "", owners: ownersOf(rosters.league, platform) }],
    listed: new Set<string>(),
  };
  const rows = yourNews(got.news.rows, (r) => standing(r, followed).rank === 0, props.inJobs);
  return { today: got.news.today, rows };
}

/** What a read brought, or null: still on its way, failed, or not asked. */
function useRead<T>(read: () => Promise<T | null>, key: string, ask: boolean): T | null {
  const [found, setFound] = useState<T | null>(null);
  useEffect(() => {
    if (!ask) return undefined;
    let live = true;
    setFound(null);
    void read().then(
      (got) => live && setFound(() => got),
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, [key, ask]);
  return ask ? found : null;
}

function Way(props: {
  readonly to: string;
  readonly onOpen: (id: string) => void;
  readonly children: string;
}): JSX.Element {
  return (
    <button type="button" class="otl-way" onClick={() => props.onOpen(props.to)}>
      {props.children}
    </button>
  );
}

function NewsCard(props: { readonly news: News }): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby="otl-side-news">
      <h2 id="otl-side-news">News of your players</h2>
      <ul>
        {props.news.rows.map((row) => (
          <li key={`${row.playerId}-${row.day}`} class="ot-taps">
            <Tap
              player={{
                playerId: row.playerId,
                name: row.name,
                position: row.position,
                team: row.team ?? "",
              }}
            />
            <span>
              <strong>{row.name}</strong>{" "}
              {row.facts.map((f) => changeWords(f, row.position)).join(" ")}{" "}
              <small class="otl-named-meta">{dayTitle(row.day, props.news.today)}</small>
            </span>
          </li>
        ))}
      </ul>
      <p class="otl-ways">
        <a class="otl-way" href="/app/today/?only=mine">
          All news
        </a>
      </p>
    </section>
  );
}

const record = (t: LuckTeamOut): string =>
  t.ties > 0 ? `${t.wins}-${t.losses}-${t.ties}` : `${t.wins}-${t.losses}`;

interface Season {
  readonly odds: PlayoffOdds | null;
  readonly card: TransactionCard | null;
  readonly mine: number;
}

/** The league's season so far, for your team; null where neither read says which it is. */
export function seasonOf(read: SeasonRead): Season | null {
  const odds = read.odds.kind === "ok" ? read.odds.odds : null;
  const card = read.card.kind === "ok" ? read.card.card : null;
  const mine = odds?.mine ?? card?.mine ?? null;
  return mine === null ? null : { odds, card, mine };
}

/** Next week's game, from Playoff odds' "Games left". */
export function nextUp(season: Season, week: number) {
  const { odds, card, mine } = season;
  const game = odds?.ahead.find((g) => g.week === week + 1 && g.team === mine);
  if (odds === null || game === undefined) return null;
  const them = card?.luck?.teams.find((t) => t.team === game.opponent);
  return {
    week: game.week,
    name: teamLabelFor(odds.teamNames, game.opponent, mine),
    record: them === undefined ? null : record(them),
    chance: percent(game.chance),
  };
}

function NextCard(props: {
  readonly next: NonNullable<ReturnType<typeof nextUp>>;
  readonly onOpen: (id: string) => void;
}): JSX.Element {
  const { next } = props;
  return (
    <section class="ots-card" aria-labelledby="otl-side-next">
      <h2 id="otl-side-next">Next up</h2>
      <p>
        Week {next.week}: <strong>{next.name}</strong>
        {next.record !== null && ` (${next.record})`}. Your chance to win: {next.chance}.
      </p>
      <p class="otl-ways">
        <Way to="weeks-ahead" onOpen={props.onOpen}>
          Weeks ahead
        </Way>
      </p>
    </section>
  );
}

function standingLine(card: TransactionCard | null, mine: number): string | null {
  const order = standingsOrder(card?.luck?.teams ?? []);
  const at = order.findIndex((t) => t.team === mine);
  const team = order[at];
  const leader = order[0];
  if (team === undefined || leader === undefined) return null;
  const games = gamesBehind(team, leader);
  const behind =
    at === 0
      ? "in first"
      : games <= 0
        ? "level with first"
        : `${games} ${games === 1 ? "game" : "games"} behind first`;
  return `${ordinal(at + 1)} of ${order.length} at ${record(team)}, ${behind}.`;
}

function playoffLine(odds: PlayoffOdds | null, mine: number): string | null {
  const curve = odds?.teams.find((t) => t.team === mine)?.playoffs;
  const now = curve?.at(-1);
  if (now === undefined) return null;
  const before = curve?.at(-2);
  const by = before === undefined ? null : Math.round((now - before) * 100);
  const change =
    by === null
      ? ""
      : by === 0
        ? ", the same as last week"
        : `, ${by > 0 ? "up" : "down"} ${Math.abs(by)} since last week`;
  return `Playoff chance ${percent(now)}${change}.`;
}

function PlaceCard(props: {
  readonly season: Season;
  readonly onOpen: (id: string) => void;
}): JSX.Element | null {
  const { card, odds, mine } = props.season;
  const place = standingLine(card, mine);
  const playoffs = playoffLine(odds, mine);
  if (place === null && playoffs === null) return null;
  return (
    <section class="ots-card" aria-labelledby="otl-side-place">
      <h2 id="otl-side-place">Your place</h2>
      {place !== null && <p>{place}</p>}
      {playoffs !== null && <p>{playoffs}</p>}
      <p class="otl-ways">
        {place !== null && (
          <Way to="standings" onOpen={props.onOpen}>
            Standings
          </Way>
        )}
        {playoffs !== null && (
          <Way to="odds" onOpen={props.onOpen}>
            Playoff odds
          </Way>
        )}
      </p>
    </section>
  );
}

/** Shows the cards from the top until one would end far past the other column. */
export function level(cards: HTMLElement, other: Element): void {
  const all = [...cards.children] as HTMLElement[];
  for (const card of all) card.hidden = false;
  const limit = other.getBoundingClientRect().bottom + SLACK;
  const past = all.findIndex((card) => card.getBoundingClientRect().bottom > limit);
  if (past >= 0) for (const card of all.slice(past)) card.hidden = true;
}

function useLevel() {
  const ref = useRef<HTMLDivElement>(null);
  const measure = (): void => {
    const cards = ref.current;
    const other = cards?.closest(".otl-weekpage")?.querySelector(".otl-weekmain");
    if (cards && other) level(cards, other);
  };
  useLayoutEffect(measure);
  useEffect(() => {
    const other = ref.current?.closest(".otl-weekpage")?.querySelector(".otl-weekmain");
    if (typeof ResizeObserver !== "function" || !other) return undefined;
    const watch = new ResizeObserver(measure);
    watch.observe(other);
    return () => watch.disconnect();
  }, []);
  return ref;
}

export function WeekSide(asked: WeekSideProps): JSX.Element {
  // Reads nobody asked to see: a 404 here (no read of the season yet) must not put "This
  // league isn't here any more" in the page's place.
  const props = { ...asked, fetch: unwatched(asked.fetch) };
  const { platform, leagueId, username, survival, onOpen } = props;
  const key = [platform, leagueId, username ?? "", props.token].join("\u0000");
  const news = useRead(() => readNews(props), key, true);
  const season = useRead(() => readSeason(props, leagueId).then(seasonOf), key, !survival);
  const next = season === null ? null : nextUp(season, props.week);
  const ref = useLevel();
  return (
    <>
      <style>{CSS}</style>
      <div class="otl-later" ref={ref}>
        {news !== null && news.rows.length > 0 && <NewsCard news={news} />}
        {next !== null && <NextCard next={next} onOpen={onOpen} />}
        {season !== null && <PlaceCard season={season} onOpen={onOpen} />}
      </div>
    </>
  );
}
