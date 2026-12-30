/** Player news (#2875): what happened to players in the last days, day by day, your own
 * first. Only changes the lists show; no text from anywhere else. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { NewsOut, TodayOut } from "../core/api.gen";
import type { TagsFetch } from "../core/tags";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { KeepersFetch } from "../keepers/ask";
import { Loading } from "../league/Loading";
import { loadChoice, type LeagueFetch } from "../league/load";
import { PlayerOpener, Tap } from "../player/Tap";
import { changeWords, type Change } from "../site/change-words";
import { ClubLink } from "../site/ClubLink";
import { sleeperUserOf } from "../site/league-link";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { ClubLogo } from "../teams/ClubLogo";
import { PlayerPic } from "../ui/PlayerPic";
import { SiteFooter } from "../ui/SiteNav";
import { loadNews, type LoadedNews } from "./load";
import { loadFollowed, NOBODY, standing, type Followed, type Standing } from "./mine";
import { dayTitle, missingWords, nothingSince } from "./words";

export interface TodayProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch & KeepersFetch & TagsFetch;
  /** Came from This week to see only your own. */
  readonly onlyMine?: boolean;
  /** Which of the three views the address asks for; all the news without one. */
  readonly view?: NewsView;
  /** For the Depth charts view: the team to start on, and how far back to look. */
  readonly club?: string;
  readonly days?: number;
}

export type NewsView = "all" | "moves" | "depth";

const VIEWS: readonly (readonly [NewsView, string, string])[] = [
  ["all", "All news", "/app/today/"],
  ["moves", "Moves", "/app/today/?view=moves"],
  ["depth", "Depth charts", "/app/today/?view=depth"],
];

/** A report from a view is named for what is on screen. */
const FROM = { all: "today", moves: "moves", depth: "depth-watch" } as const;

const KINDS: readonly (readonly [Change["kind"], string])[] = [
  ["injury", "Injuries"],
  ["club", "Moves"],
  ["depth", "Depth"],
  ["snaps", "Playing time"],
  ["adds", "Adds"],
];

function useNews(props: TodayProps, token: string) {
  const { fetch, serverUrl, storage } = props;
  const [news, setNews] = useState<LoadedNews | null>(null);
  const [followed, setFollowed] = useState<Followed | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setNews(null);
    void loadNews(fetch, serverUrl, token).then((got) => {
      if (live) setNews(got);
    });
    const username = sleeperUserOf(storage) ?? loadChoice(storage)?.username ?? null;
    void loadFollowed(fetch, serverUrl, token, username).then(
      (got) => {
        if (live) setFollowed(got);
      },
      () => live && setFollowed(NOBODY),
    );
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, storage, token, attempt]);
  return { news, followed, retry: (): void => setAttempt((n) => n + 1) };
}

interface Line {
  readonly row: NewsOut;
  readonly facts: readonly Change[];
  readonly at: Standing;
}

export interface Picked {
  readonly off: ReadonlySet<Change["kind"]>;
  readonly mine: boolean;
}

/** The rows to show, each day's own players first. */
export function shownLines(
  rows: readonly NewsOut[],
  followed: Followed,
  picked: Picked,
): readonly Line[] {
  return rows
    .map((row) => ({
      row,
      facts: row.facts.filter((f) => !picked.off.has(f.kind)),
      at: standing(row, followed),
    }))
    .filter((l) => l.facts.length > 0 && l.at.shown && (!picked.mine || l.at.rank === 0))
    .sort((a, b) => b.row.day.localeCompare(a.row.day) || a.at.rank - b.at.rank);
}

function yoursWords(at: Standing, several: boolean): string {
  const last = at.yoursLast;
  const words = last === undefined ? "Yours" : "Yours last season";
  return several ? `${words} in ${(last ?? at.yours).join(", ")}` : words;
}

function Row(props: { readonly line: Line; readonly several: boolean }): JSX.Element {
  const { row, facts, at } = props.line;
  const team = row.team ?? "";
  const player = { playerId: row.playerId, name: row.name, position: row.position, team };
  return (
    <li class="ot-taps">
      <Tap player={player} pic={<PlayerPic source="sleeper" player={player} />} />
      <span class="ot-news-words">
        <strong>{row.name}</strong>
        <span>{facts.map((f) => changeWords(f, row.position)).join(" ")}</span>
        {at.rank === 0 && <span class="ot-news-yours">{yoursWords(at, props.several)}</span>}
        {at.rank === 1 && <span class="ot-news-meta">On your list</span>}
      </span>
      {team !== "" && (
        <ClubLink code={team}>
          <ClubLogo code={team} />
        </ClubLink>
      )}
    </li>
  );
}

function Picks(props: {
  readonly picked: Picked;
  readonly onPick: (picked: Picked) => void;
}): JSX.Element {
  const { picked, onPick } = props;
  const toggle = (kind: Change["kind"]): void => {
    const off = new Set(picked.off);
    if (!off.delete(kind)) off.add(kind);
    onPick({ ...picked, off });
  };
  return (
    <div class="ot-news-picks">
      <div class="ot-chips" role="group" aria-label="Kinds of news">
        {KINDS.map(([kind, label]) => (
          <button
            type="button"
            key={kind}
            aria-pressed={!picked.off.has(kind)}
            onClick={() => toggle(kind)}
          >
            {label}
          </button>
        ))}
      </div>
      <label class="ot-news-mine">
        <input
          type="checkbox"
          checked={picked.mine}
          onChange={(e) => onPick({ ...picked, mine: (e.target as HTMLInputElement).checked })}
        />
        Only mine
      </label>
    </div>
  );
}

function News(props: {
  readonly news: TodayOut;
  readonly followed: Followed;
  readonly onlyMine: boolean;
}): JSX.Element {
  const { news, followed } = props;
  const [picked, setPicked] = useState<Picked>({ off: new Set(), mine: props.onlyMine });
  const lines = shownLines(news.rows, followed, picked);
  const days = [...new Set(lines.map((l) => l.row.day))];
  const several = followed.leagues.length > 1;
  return (
    <>
      <Picks picked={picked} onPick={setPicked} />
      {news.missing.length > 0 && (
        <p class="otl-note" role="status">
          {missingWords(news.missing)}
        </p>
      )}
      {lines.length === 0 && (
        <p class="ots-card" role="status">
          {news.rows.length === 0
            ? nothingSince(news.today, news.days)
            : "Nothing matches what you chose."}
        </p>
      )}
      {days.map((day) => (
        <section class="ots-card ot-news" key={day} aria-labelledby={`ot-news-${day}`}>
          <h2 id={`ot-news-${day}`}>{dayTitle(day, news.today)}</h2>
          <ul>
            {lines
              .filter((l) => l.row.day === day)
              .map((line) => (
                <Row key={line.row.playerId} line={line} several={several} />
              ))}
          </ul>
        </section>
      ))}
    </>
  );
}

interface ViewProps extends TodayProps {
  readonly token: string;
  readonly onNeedsKey: () => void;
}

/** The first view: the last days of every kind of change. */
function AllNews(props: ViewProps): JSX.Element {
  const { onNeedsKey } = props;
  const { news, followed, retry } = useNews(props, props.token);
  useEffect(() => {
    if (news?.kind === "needs-key") onNeedsKey();
  }, [news]);
  if (news === null || (news.kind === "ok" && followed === null))
    return <Loading shape="rows">Reading the news…</Loading>;
  if (news.kind === "problem")
    return <Problem page what="the news" message={news.message} onRetry={retry} />;
  if (news.kind !== "ok") return <></>;
  return <News news={news.news} followed={followed ?? NOBODY} onlyMine={props.onlyMine === true} />;
}

const NOT_LOADED = "It didn't load. Check your signal and try again.";

/** The other two views are fetched only when opened. */
function useViewCode<T>(wanted: boolean, load: () => Promise<T>) {
  const [code, setCode] = useState<T | "failed" | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!wanted) return undefined;
    let live = true;
    setCode(null);
    load().then(
      (got) => live && setCode(() => got),
      () => live && setCode("failed"),
    );
    return () => {
      live = false;
    };
  }, [wanted, attempt]);
  return { code, retry: (): void => setAttempt((n) => n + 1) };
}

const loadMoves = () => import("../moves/MovesView");
const loadDepth = () => import("../depthwatch/DepthView");

function OtherView(props: ViewProps & { readonly view: "moves" | "depth" }): JSX.Element {
  const moves = useViewCode(props.view === "moves", loadMoves);
  const depth = useViewCode(props.view === "depth", loadDepth);
  const asked = props.view === "moves" ? moves : depth;
  if (asked.code === "failed")
    return <Problem page what="this view" message={NOT_LOADED} onRetry={asked.retry} />;
  if (props.view === "moves" && moves.code !== null && moves.code !== "failed")
    return <moves.code.MovesView {...props} />;
  if (props.view === "depth" && depth.code !== null && depth.code !== "failed")
    return <depth.code.DepthView {...props} />;
  return <Loading shape="rows">Reading the list…</Loading>;
}

/** One row of three choices. Plain links, so reload and Back open the same view. */
function Views({ view }: { readonly view: NewsView }): JSX.Element {
  return (
    <nav class="ot-news-views" aria-label="Views">
      {VIEWS.map(([id, label, href]) => (
        <a key={id} href={href} {...(id === view ? { "aria-current": "page" } : {})}>
          {label}
        </a>
      ))}
    </nav>
  );
}

export function TodayApp(props: TodayProps): JSX.Element {
  const { storage, view = "all" } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [locked, setLocked] = useState(false);
  const signedOut = useSignedOut(token, locked);
  if (signedOut) {
    const useKey = (key: string): void => {
      saveRemembered(storage, { ...loadRemembered(storage), token: key });
      setToken(key);
      setLocked(false);
    };
    return <SignInPage page="today" wrongKey={locked && token !== ""} onKey={useKey} />;
  }
  const shown = { ...props, token, onNeedsKey: (): void => setLocked(true) };
  return (
    <div class="ots-frame">
      <PlayerOpener
        platform="sleeper"
        serverUrl={props.serverUrl}
        storage={storage}
        token={token}
        fetch={props.fetch}
      >
        <PageHeader
          page={null}
          help="today"
          heading="Player news"
          line="What changed, your players first."
        />
        <Views view={view} />
        {view === "all" ? (
          <>
            <AllNews {...shown} />
            <p class="ot-news-further">
              <a href="/app/today/?view=moves">Moves further back</a>
              <a href="/app/today/?view=depth">Depth charts further back</a>
            </p>
          </>
        ) : (
          <OtherView {...shown} view={view} />
        )}
        <SiteFooter from={FROM[view]} />
      </PlayerOpener>
    </div>
  );
}
