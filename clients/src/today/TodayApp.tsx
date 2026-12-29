/** Player news (#2875): what happened to players in the last days, day by day, your own
 * first. Only changes the lists show; no text from anywhere else. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { NewsOut, TodayOut } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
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
  readonly fetch: LeagueFetch;
  /** Came from This week to see only your own. */
  readonly onlyMine?: boolean;
}

const KINDS: readonly (readonly [Change["kind"], string])[] = [
  ["injury", "Injuries"],
  ["club", "Moves"],
  ["depth", "Depth"],
  ["snaps", "Playing time"],
  ["adds", "Adds"],
];

function useNews(props: TodayProps, token: string, waiting: boolean) {
  const { fetch, serverUrl, storage } = props;
  const [news, setNews] = useState<LoadedNews | null>(null);
  const [followed, setFollowed] = useState<Followed | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (waiting) return undefined;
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
  }, [fetch, serverUrl, storage, token, waiting, attempt]);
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
        {at.rank === 0 && (
          <span class="ot-news-yours">
            {props.several ? `Yours in ${at.yours.join(", ")}` : "Yours"}
          </span>
        )}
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

export function TodayApp(props: TodayProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [locked, setLocked] = useState(false);
  const signedOut = useSignedOut(token, locked);
  const { news, followed, retry } = useNews(props, token, signedOut);
  useEffect(() => {
    if (news?.kind === "needs-key") setLocked(true);
  }, [news]);
  if (signedOut) {
    const useKey = (key: string): void => {
      saveRemembered(storage, { ...loadRemembered(storage), token: key });
      setToken(key);
      setLocked(false);
    };
    return <SignInPage page="today" wrongKey={locked && token !== ""} onKey={useKey} />;
  }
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
        {news === null || (news.kind === "ok" && followed === null) ? (
          <Loading shape="rows">Reading the news…</Loading>
        ) : news.kind === "problem" ? (
          <Problem page what="the news" message={news.message} onRetry={retry} />
        ) : news.kind === "ok" ? (
          <News news={news.news} followed={followed ?? NOBODY} onlyMine={props.onlyMine === true} />
        ) : null}
        <SiteFooter from="today" />
      </PlayerOpener>
    </div>
  );
}
